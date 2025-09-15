"""
EventDashboardManager.py
이벤트 기록 대시보드 전용 모듈
"""
import sqlite3
from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class EventDashboardManager:
    """이벤트 대시보드 관리 클래스"""
    
    def __init__(self, db_path='parking_motion.db'):
        self.db_path = db_path
    
    def get_events_for_dashboard(self, filters: Dict = None, limit: int = 200) -> Dict:
        """이벤트 대시보드용 데이터 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 기본 쿼리
            query = 'SELECT * FROM events WHERE 1=1'
            params = []
            
            # 필터 적용
            if filters:
                if filters.get('event_type'):
                    query += ' AND event_type = ?'
                    params.append(filters['event_type'])
                
                if filters.get('vehicle_type'):
                    if filters['vehicle_type'] == 'ev':
                        query += ' AND is_ev = 1'
                    elif filters['vehicle_type'] == 'general':
                        query += ' AND is_ev = 0'
                
                if filters.get('date'):
                    query += ' AND DATE(timestamp) = DATE(?)'
                    params.append(filters['date'])
                
                if filters.get('client_id'):
                    query += ' AND client_id = ?'
                    params.append(filters['client_id'])
                
                if filters.get('parking_spot'):
                    query += ' AND parking_spot = ?'
                    params.append(filters['parking_spot'])
            
            query += ' ORDER BY timestamp DESC LIMIT ?'
            params.append(limit)
            
            cursor.execute(query, params)
            events = []
            
            for row in cursor.fetchall():
                event = dict(row)
                event['is_ev'] = bool(event['is_ev'])
                # 주차 시간 포맷팅
                if event.get('duration_minutes'):
                    hours = event['duration_minutes'] // 60
                    minutes = event['duration_minutes'] % 60
                    event['duration_formatted'] = f"{hours}시간 {minutes}분" if hours > 0 else f"{minutes}분"
                events.append(event)
            
            # 통계 계산
            statistics = self._calculate_event_statistics(cursor)
            
            # 시간대별 분석
            hourly_analysis = self._get_hourly_analysis(cursor)
            
            return {
                'events': events,
                'statistics': statistics,
                'hourly_analysis': hourly_analysis,
                'last_update': datetime.now().isoformat()
            }
    
    def _calculate_event_statistics(self, cursor) -> Dict:
        """이벤트 통계 계산"""
        today = datetime.now().strftime('%Y-%m-%d')
        
        # 오늘 통계
        cursor.execute('''
            SELECT 
                COUNT(CASE WHEN event_type = 'entry' THEN 1 END) as today_entries,
                COUNT(CASE WHEN event_type = 'exit' THEN 1 END) as today_exits,
                COUNT(CASE WHEN is_ev = 1 THEN 1 END) as today_ev,
                COUNT(*) as today_total
            FROM events
            WHERE DATE(timestamp) = DATE(?)
        ''', (today,))
        today_stats = dict(cursor.fetchone())
        
        # 전체 통계
        cursor.execute('''
            SELECT 
                COUNT(*) as total_events,
                COUNT(CASE WHEN event_type = 'entry' THEN 1 END) as total_entries,
                COUNT(CASE WHEN event_type = 'exit' THEN 1 END) as total_exits,
                COUNT(CASE WHEN is_ev = 1 THEN 1 END) as total_ev,
                AVG(CASE WHEN duration_minutes IS NOT NULL THEN duration_minutes END) as avg_duration
            FROM events
        ''')
        total_stats = dict(cursor.fetchone())
        
        # 이번 주 통계
        week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
        cursor.execute('''
            SELECT 
                COUNT(*) as week_total,
                COUNT(CASE WHEN event_type = 'entry' THEN 1 END) as week_entries,
                COUNT(CASE WHEN event_type = 'exit' THEN 1 END) as week_exits
            FROM events
            WHERE DATE(timestamp) >= DATE(?)
        ''', (week_ago,))
        week_stats = dict(cursor.fetchone())
        
        return {
            'today': today_stats,
            'total': total_stats,
            'week': week_stats
        }
    
    def _get_hourly_analysis(self, cursor) -> List[Dict]:
        """시간대별 이용 분석"""
        cursor.execute('''
            SELECT 
                strftime('%H', timestamp) as hour,
                COUNT(CASE WHEN event_type = 'entry' THEN 1 END) as entries,
                COUNT(CASE WHEN event_type = 'exit' THEN 1 END) as exits,
                COUNT(*) as total
            FROM events
            WHERE DATE(timestamp) = DATE('now')
            GROUP BY hour
            ORDER BY hour
        ''')
        
        hourly_data = []
        for row in cursor.fetchall():
            hourly_data.append(dict(row))
        
        return hourly_data
    
    def get_event_details(self, event_id: int) -> Optional[Dict]:
        """특정 이벤트 상세 정보 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM events WHERE id = ?', (event_id,))
            row = cursor.fetchone()
            
            if row:
                event = dict(row)
                event['is_ev'] = bool(event['is_ev'])
                return event
            
            return None
    
    def get_parking_history(self, license_plate: str) -> List[Dict]:
        """특정 차량의 주차 이력 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT * FROM events 
                WHERE license_plate = ?
                ORDER BY timestamp DESC
            ''', (license_plate,))
            
            history = []
            for row in cursor.fetchall():
                event = dict(row)
                event['is_ev'] = bool(event['is_ev'])
                history.append(event)
            
            return history
    
    def get_spot_history(self, client_id: str, parking_spot: int, days: int = 7) -> List[Dict]:
        """특정 주차면의 이용 이력 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            date_from = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
            
            cursor.execute('''
                SELECT * FROM events 
                WHERE client_id = ? AND parking_spot = ? 
                AND DATE(timestamp) >= DATE(?)
                ORDER BY timestamp DESC
            ''', (client_id, parking_spot, date_from))
            
            history = []
            for row in cursor.fetchall():
                event = dict(row)
                event['is_ev'] = bool(event['is_ev'])
                history.append(event)
            
            return history
    
    def export_events_csv(self, events: List[Dict]) -> str:
        """이벤트 데이터를 CSV 형식으로 변환"""
        if not events:
            return ""
        
        headers = [
            '시간', '유형', '주차면', '번호판', '차량종류',
            '주차시간(분)', '클라이언트', '위치', '신뢰도'
        ]
        
        rows = []
        for e in events:
            rows.append([
                e['timestamp'],
                '입차' if e['event_type'] == 'entry' else '출차',
                e['parking_spot'],
                e.get('license_plate', ''),
                '전기차' if e['is_ev'] else '일반차',
                e.get('duration_minutes', ''),
                e['client_id'],
                e['location'],
                f"{e.get('confidence', 0):.2f}" if e.get('confidence') else ''
            ])
        
        csv_content = ','.join(headers) + '\n'
        for row in rows:
            csv_content += ','.join(str(cell) for cell in row) + '\n'
        
        return csv_content
    
    def get_daily_summary(self, date: str = None) -> Dict:
        """일일 요약 보고서 생성"""
        if not date:
            date = datetime.now().strftime('%Y-%m-%d')
        
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 일일 통계
            cursor.execute('''
                SELECT 
                    COUNT(DISTINCT CASE WHEN event_type = 'entry' THEN license_plate END) as unique_vehicles,
                    COUNT(CASE WHEN event_type = 'entry' THEN 1 END) as total_entries,
                    COUNT(CASE WHEN event_type = 'exit' THEN 1 END) as total_exits,
                    AVG(CASE WHEN duration_minutes IS NOT NULL THEN duration_minutes END) as avg_duration,
                    MAX(duration_minutes) as max_duration,
                    MIN(CASE WHEN duration_minutes > 0 THEN duration_minutes END) as min_duration
                FROM events
                WHERE DATE(timestamp) = DATE(?)
            ''', (date,))
            
            summary = dict(cursor.fetchone())
            
            # 시간대별 피크 타임 찾기
            cursor.execute('''
                SELECT 
                    strftime('%H', timestamp) as hour,
                    COUNT(*) as count
                FROM events
                WHERE DATE(timestamp) = DATE(?) AND event_type = 'entry'
                GROUP BY hour
                ORDER BY count DESC
                LIMIT 1
            ''', (date,))
            
            peak_row = cursor.fetchone()
            if peak_row:
                summary['peak_hour'] = f"{peak_row['hour']}시"
                summary['peak_count'] = peak_row['count']
            
            # 주차면별 이용률
            cursor.execute('''
                SELECT 
                    parking_spot,
                    COUNT(*) as usage_count
                FROM events
                WHERE DATE(timestamp) = DATE(?) AND event_type = 'entry'
                GROUP BY parking_spot
                ORDER BY usage_count DESC
            ''', (date,))
            
            spot_usage = []
            for row in cursor.fetchall():
                spot_usage.append(dict(row))
            
            summary['spot_usage'] = spot_usage
            summary['date'] = date
            
            return summary
    
    def get_realtime_activity(self, minutes: int = 30) -> List[Dict]:
        """최근 실시간 활동 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            time_threshold = (datetime.now() - timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M:%S')
            
            cursor.execute('''
                SELECT * FROM events
                WHERE timestamp >= ?
                ORDER BY timestamp DESC
            ''', (time_threshold,))
            
            activities = []
            for row in cursor.fetchall():
                event = dict(row)
                event['is_ev'] = bool(event['is_ev'])
                # 경과 시간 계산
                event_time = datetime.strptime(event['timestamp'], '%Y-%m-%d %H:%M:%S.%f' if '.' in event['timestamp'] else '%Y-%m-%d %H:%M:%S')
                elapsed = datetime.now() - event_time
                event['elapsed_minutes'] = int(elapsed.total_seconds() / 60)
                activities.append(event)
            
            return activities