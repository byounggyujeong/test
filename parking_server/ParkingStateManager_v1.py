"""
ParkingStateManager.py
핵심 주차 상태 관리 모듈
- 차량 정보 감지
- DB 저장
- 메인 대시보드 관련 기능
"""
import sqlite3
from datetime import datetime, timedelta
import logging
from dataclasses import dataclass, asdict
from typing import Optional, Dict, List, Tuple
import json

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@dataclass
class ParkingEvent:
    """주차 이벤트 정보"""
    event_type: str  # 'entry' or 'exit'
    parking_spot: int
    license_plate: str
    is_ev: bool
    event_time: str
    client_id: str
    location: str
    confidence: float
    duration_minutes: Optional[int] = None
    roi_image_filename: Optional[str] = None
    full_image_filename: Optional[str] = None

class ParkingStateManager:
    """주차 상태 관리 클래스"""
    
    def __init__(self, db_path='parking_motion.db'):
        self.db_path = db_path
        self.parking_states = {}  # {(client_id, spot_id): state}
        self.plate_locations = {}  # {license_plate: (client_id, spot_id, entry_time)}
        self.init_database()
        self.load_current_states()
    
    def init_database(self):
        """데이터베이스 초기화"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # 이벤트 테이블
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id TEXT NOT NULL,
                    location TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    parking_spot INTEGER NOT NULL,
                    license_plate TEXT,
                    is_ev BOOLEAN,
                    confidence REAL,
                    timestamp TEXT NOT NULL,
                    duration_minutes INTEGER,
                    roi_image_filename TEXT,
                    full_image_filename TEXT,
                    received_at TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # 현재 주차 상태 테이블
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS current_parking_status (
                    client_id TEXT NOT NULL,
                    parking_spot INTEGER NOT NULL,
                    license_plate TEXT,
                    is_ev BOOLEAN,
                    entry_time TEXT,
                    last_update TEXT,
                    PRIMARY KEY (client_id, parking_spot)
                )
            ''')
            
            # 인덱스 생성
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_events_timestamp 
                ON events(timestamp DESC)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_events_client_spot 
                ON events(client_id, parking_spot)
            ''')
            
            conn.commit()
            logger.info("Database initialized successfully")
    
    def load_current_states(self):
        """DB에서 현재 주차 상태 로드"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM current_parking_status')
            
            for row in cursor.fetchall():
                key = (row['client_id'], row['parking_spot'])
                self.parking_states[key] = {
                    'license_plate': row['license_plate'] or '',
                    'is_ev': bool(row['is_ev']),
                    'entry_time': row['entry_time']
                }
                
                if row['license_plate']:
                    self.plate_locations[row['license_plate']] = (
                        row['client_id'], 
                        row['parking_spot'], 
                        row['entry_time']
                    )
            
            logger.info(f"Loaded {len(self.parking_states)} parking states from database")
    
    def detect_and_process_vehicle(self, detection_data: Dict) -> List[ParkingEvent]:
        """
        차량 감지 및 처리
        Args:
            detection_data: 감지된 차량 정보
        Returns:
            생성된 이벤트 리스트
        """
        events = []
        
        # 필수 필드 검증
        required_fields = ['client_id', 'location', 'parking_spot', 'timestamp']
        for field in required_fields:
            if field not in detection_data:
                raise ValueError(f"Missing required field: {field}")
        
        # 차량 정보 추출
        client_id = detection_data['client_id']
        location = detection_data['location']
        spot_id = detection_data['parking_spot']
        license_plate = detection_data.get('license_plate', '')
        is_ev = detection_data.get('is_ev', False)
        confidence = detection_data.get('confidence', 0.0)
        timestamp = detection_data['timestamp']
        roi_image = detection_data.get('roi_image_filename')
        full_image = detection_data.get('full_image_filename')
        
        # 상태 업데이트 및 이벤트 생성
        events = self._update_parking_state(
            client_id, location, spot_id, license_plate, 
            is_ev, confidence, timestamp, roi_image, full_image
        )
        
        # DB에 저장
        for event in events:
            self.save_event_to_db(event)
            logger.info(f"Event saved: {event.event_type} - {event.license_plate} at spot {event.parking_spot}")
        
        # 현재 상태 DB 업데이트
        self.update_current_status_db(client_id, spot_id, license_plate, is_ev, timestamp)
        
        return events
    
    def _update_parking_state(self, client_id: str, location: str, spot_id: int,
                             license_plate: str, is_ev: bool, confidence: float,
                             timestamp: str, roi_image: str = None, 
                             full_image: str = None) -> List[ParkingEvent]:
        """내부 상태 업데이트 및 이벤트 생성"""
        events = []
        key = (client_id, spot_id)
        
        # 이전 상태 가져오기
        prev_state = self.parking_states.get(key, {
            'license_plate': '',
            'is_ev': False,
            'entry_time': None
        })
        
        # 같은 번호판이 다른 위치에 있었는지 확인
        if license_plate and license_plate in self.plate_locations:
            prev_client, prev_spot, prev_entry = self.plate_locations[license_plate]
            if (prev_client, prev_spot) != (client_id, spot_id):
                # 이전 위치에서 출차 이벤트 생성
                duration = self._calculate_duration(prev_entry, timestamp)
                exit_event = ParkingEvent(
                    event_type='exit',
                    parking_spot=prev_spot,
                    license_plate=license_plate,
                    is_ev=self.parking_states[(prev_client, prev_spot)]['is_ev'],
                    event_time=timestamp,
                    client_id=prev_client,
                    location=location,
                    confidence=confidence,
                    duration_minutes=duration,
                    roi_image_filename=roi_image,
                    full_image_filename=full_image
                )
                events.append(exit_event)
                del self.plate_locations[license_plate]
                self.parking_states[(prev_client, prev_spot)] = {
                    'license_plate': '',
                    'is_ev': False,
                    'entry_time': None
                }
        
        # 현재 주차면 상태 업데이트
        if not prev_state['license_plate'] and license_plate:
            # 입차
            entry_event = ParkingEvent(
                event_type='entry',
                parking_spot=spot_id,
                license_plate=license_plate,
                is_ev=is_ev,
                event_time=timestamp,
                client_id=client_id,
                location=location,
                confidence=confidence,
                roi_image_filename=roi_image,
                full_image_filename=full_image
            )
            events.append(entry_event)
            
            self.parking_states[key] = {
                'license_plate': license_plate,
                'is_ev': is_ev,
                'entry_time': timestamp
            }
            self.plate_locations[license_plate] = (client_id, spot_id, timestamp)
            
        elif prev_state['license_plate'] and not license_plate:
            # 출차
            if prev_state['license_plate'] in self.plate_locations:
                duration = self._calculate_duration(prev_state['entry_time'], timestamp)
                exit_event = ParkingEvent(
                    event_type='exit',
                    parking_spot=spot_id,
                    license_plate=prev_state['license_plate'],
                    is_ev=prev_state['is_ev'],
                    event_time=timestamp,
                    client_id=client_id,
                    location=location,
                    confidence=confidence,
                    duration_minutes=duration,
                    roi_image_filename=roi_image,
                    full_image_filename=full_image
                )
                events.append(exit_event)
                del self.plate_locations[prev_state['license_plate']]
            
            self.parking_states[key] = {
                'license_plate': '',
                'is_ev': False,
                'entry_time': None
            }
        
        return events
    
    def save_event_to_db(self, event: ParkingEvent):
        """이벤트를 DB에 저장"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO events (
                    client_id, location, event_type, parking_spot,
                    license_plate, is_ev, confidence, timestamp,
                    duration_minutes, roi_image_filename, full_image_filename,
                    received_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                event.client_id,
                event.location,
                event.event_type,
                event.parking_spot,
                event.license_plate,
                event.is_ev,
                event.confidence,
                event.event_time,
                event.duration_minutes,
                event.roi_image_filename,
                event.full_image_filename,
                datetime.now().isoformat()
            ))
            conn.commit()
    
    def update_current_status_db(self, client_id: str, parking_spot: int,
                                 license_plate: str, is_ev: bool, timestamp: str):
        """현재 주차 상태 DB 업데이트"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            if license_plate:
                # 입차 또는 업데이트
                cursor.execute('''
                    INSERT OR REPLACE INTO current_parking_status 
                    (client_id, parking_spot, license_plate, is_ev, entry_time, last_update)
                    VALUES (?, ?, ?, ?, 
                        COALESCE((SELECT entry_time FROM current_parking_status 
                                  WHERE client_id = ? AND parking_spot = ? AND license_plate = ?), ?),
                        ?)
                ''', (client_id, parking_spot, license_plate, is_ev,
                      client_id, parking_spot, license_plate, timestamp, timestamp))
            else:
                # 출차 - 빈 상태로 업데이트
                cursor.execute('''
                    INSERT OR REPLACE INTO current_parking_status 
                    (client_id, parking_spot, license_plate, is_ev, entry_time, last_update)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (client_id, parking_spot, '', False, None, timestamp))
            
            conn.commit()
    
    def get_dashboard_data(self) -> Dict:
        """메인 대시보드용 데이터 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 현재 주차 상태
            cursor.execute('SELECT * FROM current_parking_status ORDER BY client_id, parking_spot')
            parking_status = {}
            
            for row in cursor.fetchall():
                # 템플릿과 호환되는 키 형식 사용
                key = (row['client_id'], row['parking_spot'])
                status = dict(row)
                status['is_ev'] = bool(row['is_ev'])
                
                # 주차 시간 계산
                if row['entry_time']:
                    status['parking_duration'] = self.calculate_parking_duration(row['entry_time'])
                else:
                    status['parking_duration'] = None
                
                parking_status[key] = status
            
            # 통계 계산
            total_spots = len(parking_status)
            occupied_spots = sum(1 for s in parking_status.values() if s['license_plate'])
            ev_count = sum(1 for s in parking_status.values() if s['is_ev'] and s['license_plate'])
            
            # 최근 이벤트
            cursor.execute('''
                SELECT * FROM events 
                ORDER BY timestamp DESC 
                LIMIT 10
            ''')
            recent_events = [dict(row) for row in cursor.fetchall()]
            
            return {
                'parking_status': parking_status,
                'statistics': {
                    'total_spots': total_spots,
                    'occupied_spots': occupied_spots,
                    'ev_count': ev_count,
                    'occupancy_rate': round(occupied_spots / total_spots * 100, 1) if total_spots > 0 else 0
                },
                'recent_events': recent_events,
                'last_update': datetime.now().isoformat()
            }
    
    def calculate_parking_duration(self, entry_time: str) -> Dict:
        """주차 시간 계산"""
        if not entry_time:
            return {'hours': 0, 'minutes': 0, 'total_minutes': 0, 'formatted': '0분'}
        
        try:
            # 다양한 시간 형식 처리
            for fmt in ["%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"]:
                try:
                    entry_dt = datetime.strptime(entry_time, fmt)
                    break
                except ValueError:
                    continue
            else:
                return {'hours': 0, 'minutes': 0, 'total_minutes': 0, 'formatted': '0분'}
            
            current_dt = datetime.now()
            duration = current_dt - entry_dt
            total_minutes = int(duration.total_seconds() / 60)
            hours = total_minutes // 60
            minutes = total_minutes % 60
            
            return {
                'hours': hours,
                'minutes': minutes,
                'total_minutes': total_minutes,
                'formatted': f"{hours}시간 {minutes}분" if hours > 0 else f"{minutes}분"
            }
        except Exception as e:
            logger.error(f"Duration calculation error: {e}")
            return {'hours': 0, 'minutes': 0, 'total_minutes': 0, 'formatted': '0분'}
    
    def _calculate_duration(self, entry_time: str, exit_time: str) -> int:
        """두 시간 사이의 분 단위 계산"""
        if not entry_time:
            return 0
        
        try:
            for fmt in ["%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"]:
                try:
                    entry_dt = datetime.strptime(entry_time, fmt)
                    exit_dt = datetime.strptime(exit_time, fmt)
                    break
                except ValueError:
                    continue
            else:
                return 0
            
            return int((exit_dt - entry_dt).total_seconds() / 60)
        except Exception as e:
            logger.error(f"Duration calculation error: {e}")
            return 0