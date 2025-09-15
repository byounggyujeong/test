"""
main_server.py
리팩토링된 중앙 관제 서버
각 대시보드 매니저를 통합하여 운영
"""
from flask import Flask, request, jsonify, render_template, send_from_directory
from flask_socketio import SocketIO, emit
import logging
from datetime import datetime
import os
import base64
import cv2
import numpy as np
import threading
import queue
import shutil
from typing import Dict, Optional
import ctypes
import json

# 커스텀 모듈 임포트
from ParkingStateManager_v1 import ParkingStateManager, ParkingEvent
from ViolationDashboardManager_v1 import ViolationDashboardManager
from EventDashboardManager_v1 import EventDashboardManager
from FireDashboardManager_v1 import FireDashboardManager

# Flask 앱 설정
app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 경로 설정
DATABASE = 'parking_motion.db'
UPLOAD_FOLDER = 'uploads'
VIOLATIONS_FOLDER = 'violations'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(VIOLATIONS_FOLDER, exist_ok=True)

# TSANPR 엔진 클래스
class TSANPR:
    """TS-ANPR DLL 래퍼 클래스"""
    def __init__(self, dll_path):
        try:
            self.dll = ctypes.WinDLL(dll_path)
            
            # 함수 프로토타입 설정
            self.dll.anpr_initialize.argtypes = [ctypes.c_char_p]
            self.dll.anpr_initialize.restype = ctypes.c_char_p
            
            self.dll.anpr_read_pixels.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p
            ]
            self.dll.anpr_read_pixels.restype = ctypes.c_char_p
            
        except Exception as e:
            raise Exception(f"Failed to load TSANPR DLL: {e}")
    
    def anpr_initialize(self, options):
        result = self.dll.anpr_initialize(options.encode('utf-8'))
        return result.decode('utf-8') if result else None
    
    def anpr_read_pixels(self, pixels, width, height, stride, pixel_format, output_format, options):
        result = self.dll.anpr_read_pixels(
            pixels, width, height, stride,
            pixel_format.encode('utf-8'),
            output_format.encode('utf-8'),
            options.encode('utf-8')
        )
        return result.decode('utf-8') if result else None

class TSANPRWrapper:
    """TSANPR 엔진 래퍼"""
    def __init__(self, engine_path: str):
        self.tsanpr = TSANPR(engine_path)
        error = self.tsanpr.anpr_initialize("json;country=KR")
        if error:
            logger.error(f"ANPR 초기화 실패: {error}")
        else:
            logger.info("ANPR 엔진 초기화 성공")
    
    def detect_license_plate(self, image) -> Optional[Dict]:
        """이미지에서 번호판 인식"""
        try:
            _, encoded = cv2.imencode('.jpg', image)
            img_bytes = encoded.tobytes()
            
            buf = (ctypes.c_ubyte * len(img_bytes)).from_buffer_copy(img_bytes)
            ptr = ctypes.cast(buf, ctypes.c_void_p)
            
            result = self.tsanpr.anpr_read_pixels(
                ptr, len(img_bytes), 0, 0, "encoded", "json", "vm"
            )
            
            if result:
                parsed = json.loads(result)
                return parsed
            return None
        except Exception as e:
            logger.error(f"License plate detection error: {e}")
            return None

# 전역 매니저 객체
anpr_wrapper = None
parking_manager = ParkingStateManager(DATABASE)
violation_manager = ViolationDashboardManager(DATABASE)
event_manager = EventDashboardManager(DATABASE)
fire_manager = FireDashboardManager(DATABASE)
processing_queue = queue.Queue()

def processing_worker():
    """백그라운드 처리 워커"""
    global anpr_wrapper
    
    while True:
        try:
            task = processing_queue.get()
            if task is None:
                break
            
            # 이미지 디코딩
            roi_image_data = base64.b64decode(task['roi_image'])
            roi_image_array = np.frombuffer(roi_image_data, np.uint8)
            roi_image = cv2.imdecode(roi_image_array, cv2.IMREAD_COLOR)
            
            # 번호판 인식
            result = anpr_wrapper.detect_license_plate(roi_image)
            
            license_plate = ""
            is_ev = False
            confidence = 0.0
            
            if result and isinstance(result, list) and len(result) > 0:
                plate_info = result[0]
                license_plate = plate_info.get('text', '')
                confidence = plate_info.get('conf', {}).get('plate', 0.0)
                is_ev = plate_info.get('ev', False)
                
                # 번호판 뒤 4자리만 저장 (프라이버시)
                if len(license_plate) > 4:
                    license_plate = license_plate[-4:]
            
            # 이미지 저장
            timestamp_for_file = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            roi_filename = f"{timestamp_for_file}_{task['client_id']}_spot{task['parking_spot']}_roi.jpg"
            full_filename = f"{timestamp_for_file}_{task['client_id']}_spot{task['parking_spot']}_full.jpg"
            
            roi_path = os.path.join(UPLOAD_FOLDER, roi_filename)
            cv2.imwrite(roi_path, roi_image)
            
            full_path = None
            if task.get('full_frame'):
                full_image_data = base64.b64decode(task['full_frame'])
                full_image_array = np.frombuffer(full_image_data, np.uint8)
                full_image = cv2.imdecode(full_image_array, cv2.IMREAD_COLOR)
                full_path = os.path.join(UPLOAD_FOLDER, full_filename)
                cv2.imwrite(full_path, full_image)
            
            # 감지 데이터 구성
            detection_data = {
                'client_id': task['client_id'],
                'location': task['location'],
                'parking_spot': task['parking_spot'],
                'license_plate': license_plate,
                'is_ev': is_ev,
                'confidence': confidence,
                'timestamp': task['timestamp'],
                'roi_image_filename': roi_filename,
                'full_image_filename': full_filename
            }
            
            # ParkingStateManager를 통한 처리
            events = parking_manager.detect_and_process_vehicle(detection_data)
            
            # 위반 체크
            if license_plate:
                check_and_create_violation(
                    task['client_id'],
                    task['parking_spot'],
                    license_plate,
                    is_ev,
                    task['timestamp'],
                    roi_path,
                    full_path if full_path else roi_path
                )
            
            # 웹소켓으로 실시간 업데이트 전송
            for event in events:
                socketio.emit('parking_update', {
                    'event': {
                        'event_type': event.event_type,
                        'parking_spot': event.parking_spot,
                        'license_plate': event.license_plate,
                        'is_ev': event.is_ev,
                        'event_time': event.event_time,
                        'client_id': event.client_id,
                        'duration_minutes': event.duration_minutes
                    },
                    'roi_image': roi_filename,
                    'full_image': full_filename
                })
            
            logger.info(f"Processed motion detection: {task['client_id']} - Spot {task['parking_spot']}")
            
        except Exception as e:
            logger.error(f"Processing error: {e}", exc_info=True)

def check_and_create_violation(client_id: str, spot_id: int, license_plate: str,
                              is_ev: bool, timestamp: str, roi_path: str, full_path: str):
    """위반 체크 및 생성"""
    # 현재 주차 상태 확인
    parking_data = parking_manager.get_dashboard_data()
    
    # parking_status에서 해당 주차면 찾기
    spot_status = None
    for key, status in parking_data['parking_status'].items():
        if key == (client_id, spot_id):
            spot_status = status
            break
    
    if not spot_status or not spot_status.get('entry_time'):
        return
    
    duration = spot_status.get('parking_duration')
    if not duration:
        return
    
    total_minutes = duration['total_minutes']
    
    # 위반 조건 체크
    violation_type = None
    if not is_ev and total_minutes >= 10:
        violation_type = 'general_overtime'
    elif is_ev and total_minutes >= 840:  # 14시간
        violation_type = 'ev_overtime_14h'
    elif is_ev and total_minutes >= 420:  # 7시간
        violation_type = 'ev_warning_7h'
    
    if violation_type:
        # 기존 위반 확인
        violations = violation_manager.get_violations_for_dashboard({
            'status': 'active'
        })
        
        existing = None
        for v in violations['violations']:
            if (v['client_id'] == client_id and 
                v['parking_spot'] == spot_id and 
                v['license_plate'] == license_plate):
                existing = v
                break
        
        if not existing:
            # 새 위반 생성
            violation_data = {
                'client_id': client_id,
                'parking_spot': spot_id,
                'license_plate': license_plate,
                'violation_type': violation_type,
                'entry_time': spot_status['entry_time'],
                'entry_image': roi_path
            }
            
            violation_id = violation_manager.create_violation(violation_data)
            
            # 위반 이미지 복사
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            violation_image = f"{timestamp_str}_{client_id}_spot{spot_id}_{violation_type}.jpg"
            violation_path = os.path.join(VIOLATIONS_FOLDER, violation_image)
            shutil.copy2(roi_path, violation_path)
            
            # 위반 업데이트
            update_data = {}
            if violation_type == 'general_overtime':
                update_data['general_10m_time'] = timestamp
                update_data['general_10m_image'] = violation_image
            elif violation_type == 'ev_warning_7h':
                update_data['warning_7h_time'] = timestamp
                update_data['warning_7h_image'] = violation_image
            elif violation_type == 'ev_overtime_14h':
                update_data['violation_14h_time'] = timestamp
                update_data['violation_14h_image'] = violation_image
            
            if update_data:
                violation_manager.update_violation(violation_id, update_data)
            
            # 위반 알림 전송
            socketio.emit('violation_alert', {
                'type': violation_type,
                'severity': 'critical' if '14h' in violation_type else 'warning',
                'duration': duration,
                'message': f'주차 위반 감지 - 주차면 {spot_id}'
            })
            
            logger.warning(f"Violation created: {violation_type} for {license_plate} at spot {spot_id}")

# Flask 라우트 - 메인 대시보드
@app.route('/')
def index():
    """메인 대시보드"""
    dashboard_data = parking_manager.get_dashboard_data()
    
    # parking_status는 이미 튜플 키를 사용하므로 그대로 전달
    return render_template('dashboard_motion.html', 
                         parking_status=dashboard_data['parking_status'],
                         statistics=dashboard_data['statistics'])

# Flask 라우트 - 이벤트 대시보드
@app.route('/events')
def events_page():
    """이벤트 기록 페이지"""
    filters = {
        'event_type': request.args.get('event_type'),
        'vehicle_type': request.args.get('vehicle_type'),
        'date': request.args.get('date')
    }
    
    # None 값 제거
    filters = {k: v for k, v in filters.items() if v}
    
    event_data = event_manager.get_events_for_dashboard(filters)
    return render_template('events_motion.html', 
                         events=event_data['events'],
                         statistics=event_data['statistics'])

# Flask 라우트 - 위반 대시보드
@app.route('/violations')
def violations_page():
    """위반 관리 페이지"""
    filters = {
        'status': request.args.get('status', 'active'),
        'violation_type': request.args.get('type')
    }
    
    # None 값 제거
    filters = {k: v for k, v in filters.items() if v}
    
    violation_data = violation_manager.get_violations_for_dashboard(filters)
    return render_template('violations.html', 
                         violations=violation_data['violations'],
                         statistics=violation_data['statistics'])

# Flask 라우트 - 화재 대시보드
@app.route('/fire_events')
def fire_events_page():
    """화재 이벤트 페이지"""
    filters = {
        'status': request.args.get('status'),
        'severity': request.args.get('severity'),
        'location': request.args.get('location')
    }
    
    # None 값 제거
    filters = {k: v for k, v in filters.items() if v}
    
    fire_data = fire_manager.get_fire_events_for_dashboard(filters)
    return render_template('fire_events.html',
                         events=fire_data['events'],
                         statistics=fire_data['statistics'])

# API 라우트 - 라즈베리파이 움직임 감지 수신
@app.route('/api/detect', methods=['POST'])
def receive_detection():
    """라즈베리파이로부터 움직임 감지 이미지 수신"""
    try:
        # API 키 확인
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer your-secure-api-key-here'):
            return jsonify({'error': 'Invalid API key'}), 401
        
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No data received'}), 400
        
        # 필수 필드 확인
        required_fields = ['client_id', 'location', 'parking_spot', 'timestamp', 'roi_image']
        for field in required_fields:
            if field not in data:
                return jsonify({'error': f'Missing field: {field}'}), 400
        
        # 처리 큐에 추가
        processing_queue.put(data)
        
        return jsonify({
            'status': 'success',
            'message': 'Motion detection image received and queued for processing'
        }), 200
        
    except Exception as e:
        logger.error(f"Error receiving detection: {e}")
        return jsonify({'error': str(e)}), 500

# API 라우트 - 화재 감지 수신
@app.route('/api/fire', methods=['POST'])
def receive_fire_detection():
    """라즈베리파이로부터 화재 감지 이벤트 수신"""
    try:
        # API 키 확인
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer your-secure-api-key-here'):
            return jsonify({'error': 'Invalid API key'}), 401
        
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No data received'}), 400
        
        # 화재 이미지 저장
        image_filename = None
        if data.get('full_frame'):
            try:
                image_data = base64.b64decode(data['full_frame'])
                timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
                image_filename = f"fire_{timestamp_str}_{data['client_id']}.jpg"
                filepath = os.path.join(UPLOAD_FOLDER, image_filename)
                
                with open(filepath, 'wb') as f:
                    f.write(image_data)
                
                data['image_filename'] = image_filename
            except Exception as e:
                logger.error(f"Error saving fire image: {e}")
        
        # 화재 이벤트 생성
        fire_event_id = fire_manager.create_fire_event(data)
        
        # WebSocket으로 화재 경보 전송
        socketio.emit('fire_alert', {
            'status': 'fire_detected',
            'client_id': data.get('client_id'),
            'location': data.get('location'),
            'confidence': data.get('confidence'),
            'timestamp': data.get('timestamp'),
            'severity': 'critical' if data.get('confidence', 0) > 0.9 else 'warning',
            'image': image_filename
        })
        
        # 30초 후 자동으로 normal로 복귀
        def reset_fire_status():
            import time
            time.sleep(30)
            fire_manager.clear_fire_status()
            socketio.emit('fire_status_update', {'status': 'normal'})
        
        reset_thread = threading.Thread(target=reset_fire_status)
        reset_thread.daemon = True
        reset_thread.start()
        
        return jsonify({
            'status': 'success',
            'message': 'Fire detection received',
            'event_id': fire_event_id
        }), 200
        
    except Exception as e:
        logger.error(f"Error receiving fire detection: {e}")
        return jsonify({'error': str(e)}), 500

# API 라우트 - 주차 상태
@app.route('/api/parking_status')
def get_parking_status():
    """현재 주차 상태 조회 API"""
    dashboard_data = parking_manager.get_dashboard_data()
    
    # API 응답을 위해 튜플 키를 문자열로 변환
    parking_status_json = {}
    for key, value in dashboard_data['parking_status'].items():
        # 튜플 (client_id, spot_id)를 "client_id_spot_id" 문자열로 변환
        if isinstance(key, tuple) and len(key) == 2:
            json_key = f"{key[0]}_{key[1]}"
            parking_status_json[json_key] = value
        else:
            parking_status_json[str(key)] = value
    
    return jsonify(parking_status_json)

# API 라우트 - 이벤트 목록
@app.route('/api/events_json')
def get_events_json():
    """이벤트 목록 JSON API"""
    filters = {
        'event_type': request.args.get('event_type'),
        'vehicle_type': request.args.get('vehicle_type'),
        'date': request.args.get('date')
    }
    filters = {k: v for k, v in filters.items() if v}
    
    event_data = event_manager.get_events_for_dashboard(filters)
    return jsonify(event_data['events'])

# API 라우트 - 위반 관리
@app.route('/api/violations')
def get_violations():
    """위반 목록 조회 API"""
    status_filter = request.args.get('status', 'all')
    filters = {'status': status_filter} if status_filter != 'all' else {}
    
    violation_data = violation_manager.get_violations_for_dashboard(filters)
    return jsonify(violation_data['violations'])

@app.route('/api/violations/<int:id>/resolve', methods=['POST'])
def resolve_violation_api(id):
    """위반 해결 API"""
    # Content-Type 확인
    if request.content_type and 'application/json' in request.content_type:
        data = request.get_json()
        resolved_by = data.get('resolved_by', 'system') if data else 'system'
        notes = data.get('notes', '') if data else ''
    else:
        # Content-Type이 없거나 다른 경우 기본값 사용
        resolved_by = 'system'
        notes = '대시보드에서 해결 처리'
    
    violation_manager.resolve_violation(id, resolved_by, notes)
    
    # 성공 응답
    return jsonify({
        'status': 'success',
        'message': 'Violation resolved successfully',
        'violation_id': id
    })

@app.route('/api/violations/<int:id>', methods=['DELETE'])
def delete_violation_api(id):
    """위반 삭제 API"""
    success = violation_manager.delete_violation(id)
    if success:
        return jsonify({'status': 'success'})
    else:
        return jsonify({'error': 'Violation not found'}), 404

# API 라우트 - 화재 이벤트
@app.route('/api/fire_events')
def get_fire_events():
    """화재 이벤트 목록 조회 API"""
    limit = request.args.get('limit', 50, type=int)
    status = request.args.get('status')
    
    filters = {'status': status} if status and status != 'all' else {}
    fire_data = fire_manager.get_fire_events_for_dashboard(filters, limit)
    
    return jsonify(fire_data['events'])

@app.route('/api/fire_events/<int:event_id>/acknowledge', methods=['POST'])
def acknowledge_fire_event(event_id):
    """화재 이벤트 확인 처리 API"""
    data = request.get_json()
    acknowledged_by = data.get('acknowledged_by', 'system') if data else 'system'
    notes = data.get('notes', '') if data else ''
    
    success = fire_manager.acknowledge_fire_event(event_id, acknowledged_by, notes)
    if success:
        return jsonify({'status': 'success', 'message': 'Fire event acknowledged'})
    else:
        return jsonify({'error': 'Fire event not found'}), 404

@app.route('/api/fire_status')
def get_fire_status():
    """현재 화재 상태 조회 API"""
    return jsonify(fire_manager.get_current_status())

@app.route('/api/fire_clear', methods=['POST'])
def clear_fire_status():
    """화재 상태 초기화 API"""
    fire_manager.clear_fire_status()
    socketio.emit('fire_status_update', {'status': 'normal'})
    return jsonify({'status': 'success', 'message': 'Fire status cleared'})

# API 라우트 - 통계
@app.route('/api/statistics')
def get_statistics():
    """전체 통계 조회 API"""
    parking_data = parking_manager.get_dashboard_data()
    event_data = event_manager.get_events_for_dashboard()
    violation_data = violation_manager.get_violations_for_dashboard()
    fire_data = fire_manager.get_fire_events_for_dashboard()
    
    return jsonify({
        'parking': parking_data['statistics'],
        'events': event_data['statistics'],
        'violations': violation_data['statistics'],
        'fire': fire_data['statistics'],
        'timestamp': datetime.now().isoformat()
    })

# API 라우트 - CSV 내보내기
@app.route('/api/export/events')
def export_events():
    """이벤트 CSV 내보내기"""
    event_data = event_manager.get_events_for_dashboard()
    csv_content = event_manager.export_events_csv(event_data['events'])
    
    response = app.response_class(
        response=csv_content,
        status=200,
        mimetype='text/csv'
    )
    response.headers['Content-Disposition'] = f'attachment; filename=events_{datetime.now().strftime("%Y%m%d")}.csv'
    return response

@app.route('/api/export/violations')
def export_violations():
    """위반 CSV 내보내기"""
    violation_data = violation_manager.get_violations_for_dashboard()
    csv_content = violation_manager.export_violations_csv(violation_data['violations'])
    
    response = app.response_class(
        response=csv_content,
        status=200,
        mimetype='text/csv'
    )
    response.headers['Content-Disposition'] = f'attachment; filename=violations_{datetime.now().strftime("%Y%m%d")}.csv'
    return response

# 정적 파일 제공
@app.route('/uploads/<filename>')
def uploaded_file(filename):
    """업로드된 이미지 제공"""
    return send_from_directory(UPLOAD_FOLDER, filename)

@app.route('/violations/<filename>')
def violation_file(filename):
    """위반 이미지 제공"""
    return send_from_directory(VIOLATIONS_FOLDER, filename)

# WebSocket 이벤트
@socketio.on('connect')
def handle_connect():
    logger.info('Client connected')
    emit('connected', {'data': 'Connected to server'})

@socketio.on('disconnect')
def handle_disconnect():
    logger.info('Client disconnected')

@socketio.on('request_update')
def handle_update_request(data):
    """클라이언트의 업데이트 요청 처리"""
    update_type = data.get('type', 'all')
    
    if update_type == 'parking' or update_type == 'all':
        dashboard_data = parking_manager.get_dashboard_data()
        
        # WebSocket 전송을 위해 튜플 키를 문자열로 변환
        parking_status_json = {}
        for key, value in dashboard_data['parking_status'].items():
            if isinstance(key, tuple) and len(key) == 2:
                json_key = f"{key[0]}_{key[1]}"
                parking_status_json[json_key] = value
            else:
                parking_status_json[str(key)] = value
        
        emit('parking_status_update', {
            'parking_status': parking_status_json,
            'statistics': dashboard_data['statistics']
        })
    
    if update_type == 'violations' or update_type == 'all':
        violations = violation_manager.get_active_violations_summary()
        emit('violations_update', violations)
    
    if update_type == 'fire' or update_type == 'all':
        fire_status = fire_manager.get_current_status()
        emit('fire_status_update', fire_status)

# 헬스 체크
@app.route('/api/health')
def health_check():
    """서버 상태 확인"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'services': {
            'anpr': anpr_wrapper is not None,
            'parking_manager': True,
            'violation_manager': True,
            'event_manager': True,
            'fire_manager': True
        }
    })

def get_engine_file_name():
    """TSANPR 엔진 파일 경로 가져오기"""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    
    possible_paths = [
        os.path.join(current_dir, "tsanpr.dll"),
        os.path.join(current_dir, "anpr", "tsanpr.dll"),
        os.path.join(current_dir, "bin", "tsanpr.dll"),
        "tsanpr.dll"
    ]
    
    for path in possible_paths:
        if os.path.exists(path):
            logger.info(f"TSANPR 엔진 발견: {path}")
            return path
    
    logger.error("TSANPR 엔진을 찾을 수 없습니다.")
    return None

def main():
    """메인 함수"""
    global anpr_wrapper
    
    # TSANPR 엔진 초기화
    engine_path = get_engine_file_name()
    if not engine_path:
        print("❌ TSANPR 엔진 파일을 찾을 수 없습니다!")
        print("tsanpr.dll 파일이 현재 디렉토리에 있는지 확인하세요.")
        return
    
    anpr_wrapper = TSANPRWrapper(engine_path)
    
    # 처리 워커 시작
    worker_thread = threading.Thread(target=processing_worker)
    worker_thread.daemon = True
    worker_thread.start()
    
    # 서버 시작
    print("="*60)
    print("🚀 리팩토링된 중앙 관제 서버")
    print("📍 모듈화된 대시보드 관리 시스템")
    print("🔍 실시간 번호판 인식 및 위반 관리")
    print("🔥 화재 감지 시스템 통합")
    print("🌐 URL: http://localhost:5000")
    print("="*60)
    print("\n✅ 활성화된 매니저:")
    print("  - ParkingStateManager: 주차 상태 관리")
    print("  - ViolationDashboardManager: 위반 관리")
    print("  - EventDashboardManager: 이벤트 기록")
    print("  - FireDashboardManager: 화재 감지")
    print("="*60)
    
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)

if __name__ == '__main__':
    main()