"""
FireDashboardManager.py
화재 감지 대시보드 전용 모듈
"""
import sqlite3
from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class FireDashboardManager:
    """화재 대시보드 관리 클래스"""
    
    def __init__(self, db_path='parking_motion.db'):
        self.db_path = db_path
        self.init_fire_tables()
        self.current_fire_status = {
            'status': 'normal',
            'last_detection': None,
            'confidence': 0.0,
            'client_id': None,
            'location': None,
            'timestamp': None
        }
    
    def init_fire_tables(self):
        """화재 관련 테이블 초기화"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # 먼저 테이블이 존재하는지 확인
            cursor.execute('''
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name='fire_events'
            ''')
            table_exists = cursor.fetchone() is not None
            
            if not table_exists:
                # 화재 이벤트 테이블 생성
                cursor.execute('''
                    CREATE TABLE fire_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        client_id TEXT NOT NULL,
                        location TEXT NOT NULL,
                        confidence REAL NOT NULL,
                        timestamp TEXT NOT NULL,
                        image_filename TEXT,
                        severity TEXT,
                        status TEXT DEFAULT 'active',
                        acknowledged_at TEXT,
                        acknowledged_by TEXT,
                        notes TEXT,
                        created_at TEXT NOT NULL
                    )
                ''')
                
                # 인덱스 생성
                cursor.execute('''
                    CREATE INDEX idx_fire_events_status 
                    ON fire_events(status)
                ''')
                cursor.execute('''
                    CREATE INDEX idx_fire_events_created 
                    ON fire_events(created_at DESC)
                ''')
            else:
                # 테이블이 이미 존재하면 status 컬럼이 있는지 확인
                cursor.execute("PRAGMA table_info(fire_events)")
                columns = [column[1] for column in cursor.fetchall()]
                
                if 'status' not in columns:
                    # status 컬럼 추가
                    cursor.execute('''
                        ALTER TABLE fire_events 
                        ADD COLUMN status TEXT DEFAULT 'active'
                    ''')
                
                if 'severity' not in columns:
                    # severity 컬럼 추가
                    cursor.execute('''
                        ALTER TABLE fire_events 
                        ADD COLUMN severity TEXT
                    ''')
                
                if 'acknowledged_at' not in columns:
                    # acknowledged_at 컬럼 추가
                    cursor.execute('''
                        ALTER TABLE fire_events 
                        ADD COLUMN acknowledged_at TEXT
                    ''')
                
                if 'acknowledged_by' not in columns:
                    # acknowledged_by 컬럼 추가
                    cursor.execute('''
                        ALTER TABLE fire_events 
                        ADD COLUMN acknowledged_by TEXT
                    ''')
                
                if 'notes' not in columns:
                    # notes 컬럼 추가
                    cursor.execute('''
                        ALTER TABLE fire_events 
                        ADD COLUMN notes TEXT
                    ''')
                
                # 인덱스가 없으면 생성
                cursor.execute('''
                    SELECT name FROM sqlite_master 
                    WHERE type='index' AND name='idx_fire_events_status'
                ''')
                if not cursor.fetchone():
                    try:
                        cursor.execute('''
                            CREATE INDEX idx_fire_events_status 
                            ON fire_events(status)
                        ''')
                    except sqlite3.OperationalError:
                        pass  # 인덱스가 이미 존재하거나 다른 문제
                
                cursor.execute('''
                    SELECT name FROM sqlite_master 
                    WHERE type='index' AND name='idx_fire_events_created'
                ''')
                if not cursor.fetchone():
                    try:
                        cursor.execute('''
                            CREATE INDEX idx_fire_events_created 
                            ON fire_events(created_at DESC)
                        ''')
                    except sqlite3.OperationalError:
                        pass
            
            # 화재 통계 테이블
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS fire_statistics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id TEXT NOT NULL,
                    location TEXT NOT NULL,
                    total_detections INTEGER DEFAULT 0,
                    last_detection TEXT,
                    UNIQUE(client_id, location)
                )
            ''')
            
            conn.commit()
    
    def get_fire_events_for_dashboard(self, filters: Dict = None, limit: int = 100) -> Dict:
        """화재 대시보드용 데이터 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 기본 쿼리
            query = 'SELECT * FROM fire_events WHERE 1=1'
            params = []
            
            # 필터 적용
            if filters:
                if filters.get('status'):
                    query += ' AND status = ?'
                    params.append(filters['status'])
                
                if filters.get('severity'):
                    query += ' AND severity = ?'
                    params.append(filters['severity'])
                
                if filters.get('location'):
                    query += ' AND location = ?'
                    params.append(filters['location'])
                
                if filters.get('date_from'):
                    query += ' AND created_at >= ?'
                    params.append(filters['date_from'])
                
                if filters.get('date_to'):
                    query += ' AND created_at <= ?'
                    params.append(filters['date_to'])
            
            query += ' ORDER BY created_at DESC LIMIT ?'
            params.append(limit)
            
            cursor.execute(query, params)
            events = [dict(row) for row in cursor.fetchall()]
            
            # 통계 계산
            statistics = self._calculate_fire_statistics(cursor)
            
            # 위치별 통계
            location_stats = self._get_location_statistics(cursor)
            
            # 시간대별 분석
            hourly_analysis = self._get_fire_hourly_analysis(cursor)
            
            return {
                'events': events,
                'statistics': statistics,
                'location_stats': location_stats,
                'hourly_analysis': hourly_analysis,
                'current_status': self.current_fire_status,
                'last_update': datetime.now().isoformat()
            }
    
    def _calculate_fire_statistics(self, cursor) -> Dict:
        """화재 통계 계산"""
        # 전체 통계
        cursor.execute('''
            SELECT 
                COUNT(*) as total_events,
                COUNT(CASE WHEN status = 'active' THEN 1 END) as active_events,
                COUNT(CASE WHEN status = 'acknowledged' THEN 1 END) as acknowledged_events,
                COUNT(CASE WHEN status = 'resolved' THEN 1 END) as resolved_events,
                COUNT(CASE WHEN severity = 'critical' THEN 1 END) as critical_events,
                COUNT(CASE WHEN severity = 'warning' THEN 1 END) as warning_events
            FROM fire_events
        ''')
        stats = dict(cursor.fetchone())
        
        # 오늘 통계
        today = datetime.now().strftime('%Y-%m-%d')
        cursor.execute('''
            SELECT COUNT(*) as today_count
            FROM fire_events
            WHERE DATE(created_at) = DATE(?)
        ''', (today,))
        stats['today'] = cursor.fetchone()['today_count']
        
        # 이번 주 통계
        week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
        cursor.execute('''
            SELECT COUNT(*) as week_count
            FROM fire_events
            WHERE DATE(created_at) >= DATE(?)
        ''', (week_ago,))
        stats['this_week'] = cursor.fetchone()['week_count']
        
        # 평균 응답 시간 (acknowledged까지)
        cursor.execute('''
            SELECT 
                AVG(CAST((julianday(acknowledged_at) - julianday(created_at)) * 24 * 60 AS INTEGER)) as avg_response_time
            FROM fire_events
            WHERE acknowledged_at IS NOT NULL
        ''')
        response_time = cursor.fetchone()['avg_response_time']
        stats['avg_response_minutes'] = round(response_time, 1) if response_time else None
        
        return stats
    
    def _get_location_statistics(self, cursor) -> List[Dict]:
        """위치별 화재 통계"""
        cursor.execute('''
            SELECT 
                location,
                COUNT(*) as total_detections,
                COUNT(CASE WHEN status = 'active' THEN 1 END) as active_count,
                MAX(created_at) as last_detection,
                AVG(confidence) as avg_confidence
            FROM fire_events
            GROUP BY location
            ORDER BY total_detections DESC
        ''')
        
        locations = []
        for row in cursor.fetchall():
            loc = dict(row)
            loc['avg_confidence'] = round(loc['avg_confidence'] * 100, 1) if loc['avg_confidence'] else 0
            locations.append(loc)
        
        return locations
    
    def _get_fire_hourly_analysis(self, cursor) -> List[Dict]:
        """시간대별 화재 감지 분석"""
        cursor.execute('''
            SELECT 
                strftime('%H', created_at) as hour,
                COUNT(*) as count,
                AVG(confidence) as avg_confidence
            FROM fire_events
            WHERE DATE(created_at) >= DATE('now', '-30 days')
            GROUP BY hour
            ORDER BY hour
        ''')
        
        hourly_data = []
        for row in cursor.fetchall():
            data = dict(row)
            data['avg_confidence'] = round(data['avg_confidence'] * 100, 1) if data['avg_confidence'] else 0
            hourly_data.append(data)
        
        return hourly_data
    
    def create_fire_event(self, event_data: Dict) -> int:
        """새 화재 이벤트 생성"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # 심각도 결정
            confidence = event_data.get('confidence', 0.0)
            severity = 'critical' if confidence > 0.9 else 'warning'
            
            cursor.execute('''
                INSERT INTO fire_events (
                    client_id, location, confidence, timestamp,
                    image_filename, severity, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                event_data['client_id'],
                event_data['location'],
                confidence,
                event_data['timestamp'],
                event_data.get('image_filename'),
                severity,
                'active',
                datetime.now().isoformat()
            ))
            
            fire_event_id = cursor.lastrowid
            
            # 통계 업데이트
            self._update_fire_statistics(cursor, event_data['client_id'], event_data['location'])
            
            conn.commit()
            
            # 현재 상태 업데이트
            self.update_current_status(event_data)
            
            logger.warning(f"🔥 Fire event created: ID={fire_event_id}, Location={event_data['location']}, Confidence={confidence:.1%}")
            
            return fire_event_id
    
    def _update_fire_statistics(self, cursor, client_id: str, location: str):
        """화재 통계 업데이트"""
        cursor.execute('''
            INSERT INTO fire_statistics (client_id, location, total_detections, last_detection)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(client_id, location) 
            DO UPDATE SET 
                total_detections = total_detections + 1,
                last_detection = ?
        ''', (client_id, location, datetime.now().isoformat(), datetime.now().isoformat()))
    
    def acknowledge_fire_event(self, event_id: int, acknowledged_by: str = 'operator', notes: str = '') -> bool:
        """화재 이벤트 확인 처리"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE fire_events 
                SET status = 'acknowledged',
                    acknowledged_at = ?,
                    acknowledged_by = ?,
                    notes = ?
                WHERE id = ?
            ''', (datetime.now().isoformat(), acknowledged_by, notes, event_id))
            conn.commit()
            
            success = cursor.rowcount > 0
            if success:
                logger.info(f"Fire event {event_id} acknowledged by {acknowledged_by}")
            
            return success
    
    def resolve_fire_event(self, event_id: int) -> bool:
        """화재 이벤트 해결 처리"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE fire_events 
                SET status = 'resolved'
                WHERE id = ?
            ''', (event_id,))
            conn.commit()
            
            success = cursor.rowcount > 0
            if success:
                logger.info(f"Fire event {event_id} resolved")
            
            return success
    
    def update_current_status(self, event_data: Dict = None):
        """현재 화재 상태 업데이트"""
        if event_data:
            self.current_fire_status = {
                'status': 'fire_detected',
                'last_detection': datetime.now().isoformat(),
                'confidence': event_data.get('confidence', 0.0),
                'client_id': event_data.get('client_id'),
                'location': event_data.get('location'),
                'timestamp': event_data.get('timestamp'),
                'image': event_data.get('image_filename')
            }
        else:
            self.current_fire_status = {
                'status': 'normal',
                'last_detection': None,
                'confidence': 0.0,
                'client_id': None,
                'location': None,
                'timestamp': None
            }
    
    def get_current_status(self) -> Dict:
        """현재 화재 상태 조회"""
        return self.current_fire_status
    
    def clear_fire_status(self):
        """화재 상태 초기화"""
        self.update_current_status(None)
        logger.info("Fire status cleared to normal")
    
    def get_fire_event_details(self, event_id: int) -> Optional[Dict]:
        """특정 화재 이벤트 상세 정보"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM fire_events WHERE id = ?', (event_id,))
            row = cursor.fetchone()
            
            return dict(row) if row else None
    
    def get_recent_fire_events(self, hours: int = 24) -> List[Dict]:
        """최근 화재 이벤트 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            time_threshold = (datetime.now() - timedelta(hours=hours)).isoformat()
            
            cursor.execute('''
                SELECT * FROM fire_events
                WHERE created_at >= ?
                ORDER BY created_at DESC
            ''', (time_threshold,))
            
            return [dict(row) for row in cursor.fetchall()]
    
    def export_fire_events_csv(self, events: List[Dict]) -> str:
        """화재 이벤트 데이터를 CSV 형식으로 변환"""
        if not events:
            return ""
        
        headers = [
            'ID', '시간', '위치', '장비', '신뢰도(%)',
            '심각도', '상태', '확인시간', '확인자', '메모'
        ]
        
        rows = []
        for e in events:
            rows.append([
                e['id'],
                e['timestamp'],
                e['location'],
                e['client_id'],
                f"{e['confidence'] * 100:.1f}",
                e.get('severity', ''),
                e['status'],
                e.get('acknowledged_at', ''),
                e.get('acknowledged_by', ''),
                e.get('notes', '')
            ])
        
        csv_content = ','.join(headers) + '\n'
        for row in rows:
            csv_content += ','.join(str(cell) for cell in row) + '\n'
        
        return csv_content
    
    def get_fire_risk_analysis(self) -> Dict:
        """화재 위험도 분석"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 최근 30일 기준 위험도 분석
            thirty_days_ago = (datetime.now() - timedelta(days=30)).isoformat()
            
            cursor.execute('''
                SELECT 
                    location,
                    COUNT(*) as event_count,
                    AVG(confidence) as avg_confidence,
                    MAX(created_at) as last_event
                FROM fire_events
                WHERE created_at >= ?
                GROUP BY location
            ''', (thirty_days_ago,))
            
            risk_zones = []
            for row in cursor.fetchall():
                zone = dict(row)
                # 위험도 점수 계산 (이벤트 수 + 평균 신뢰도)
                risk_score = zone['event_count'] * 10 + (zone['avg_confidence'] * 100)
                zone['risk_level'] = 'high' if risk_score > 50 else 'medium' if risk_score > 20 else 'low'
                zone['risk_score'] = round(risk_score, 1)
                risk_zones.append(zone)
            
            # 위험도 순으로 정렬
            risk_zones.sort(key=lambda x: x['risk_score'], reverse=True)
            
            return {
                'risk_zones': risk_zones,
                'analysis_period': '30 days',
                'generated_at': datetime.now().isoformat()
            }