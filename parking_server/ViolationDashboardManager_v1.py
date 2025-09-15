"""
ViolationDashboardManager.py
위반 관리 대시보드 전용 모듈
"""
import sqlite3
from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class ViolationDashboardManager:
    """위반 대시보드 관리 클래스"""
    
    def __init__(self, db_path='parking_motion.db'):
        self.db_path = db_path
        self.init_violations_table()
    
    def init_violations_table(self):
        """위반 테이블 초기화"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS violations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id TEXT NOT NULL,
                    parking_spot INTEGER NOT NULL,
                    license_plate TEXT NOT NULL,
                    violation_type TEXT NOT NULL,
                    entry_time TEXT NOT NULL,
                    entry_image TEXT,
                    warning_7h_time TEXT,
                    warning_7h_image TEXT,
                    violation_14h_time TEXT,
                    violation_14h_image TEXT,
                    general_10m_time TEXT,
                    general_10m_image TEXT,
                    status TEXT DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    resolved_by TEXT,
                    notes TEXT
                )
            ''')
            
            # 인덱스 생성
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_violations_status 
                ON violations(status)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_violations_created 
                ON violations(created_at DESC)
            ''')
            
            conn.commit()
    
    def get_violations_for_dashboard(self, filters: Dict = None) -> Dict:
        """위반 대시보드용 데이터 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # 기본 쿼리
            query = 'SELECT * FROM violations WHERE 1=1'
            params = []
            
            # 필터 적용
            if filters:
                if filters.get('status'):
                    query += ' AND status = ?'
                    params.append(filters['status'])
                
                if filters.get('violation_type'):
                    query += ' AND violation_type = ?'
                    params.append(filters['violation_type'])
                
                if filters.get('date_from'):
                    query += ' AND created_at >= ?'
                    params.append(filters['date_from'])
                
                if filters.get('date_to'):
                    query += ' AND created_at <= ?'
                    params.append(filters['date_to'])
            
            query += ' ORDER BY created_at DESC'
            
            cursor.execute(query, params)
            violations = [dict(row) for row in cursor.fetchall()]
            
            # 각 위반에 대한 추가 정보 계산
            for violation in violations:
                violation['duration'] = self._calculate_violation_duration(violation)
                violation['severity'] = self._determine_severity(violation)
            
            # 통계 계산
            statistics = self._calculate_statistics(cursor)
            
            return {
                'violations': violations,
                'statistics': statistics,
                'last_update': datetime.now().isoformat()
            }
    
    def _calculate_violation_duration(self, violation: Dict) -> Dict:
        """위반 시간 계산"""
        if not violation.get('entry_time'):
            return {'formatted': '알 수 없음', 'total_minutes': 0}
        
        try:
            # 다양한 시간 형식 처리
            entry_time_str = violation['entry_time']
            entry_time = None
            
            # 시간 형식 패턴들
            time_formats = [
                "%Y-%m-%d %H:%M:%S.%f",  # 마이크로초 포함
                "%Y-%m-%d %H:%M:%S",      # 기본 형식
                "%Y-%m-%dT%H:%M:%S.%f",   # ISO 형식 (마이크로초)
                "%Y-%m-%dT%H:%M:%S"       # ISO 형식
            ]
            
            for fmt in time_formats:
                try:
                    entry_time = datetime.strptime(entry_time_str, fmt)
                    break
                except ValueError:
                    continue
            
            if not entry_time:
                # 마지막 시도: 밀리초 부분 제거
                if '.' in entry_time_str:
                    entry_time_str = entry_time_str.split('.')[0]
                    entry_time = datetime.strptime(entry_time_str, "%Y-%m-%d %H:%M:%S")
                else:
                    raise ValueError(f"Unable to parse time: {entry_time_str}")
            
            # 종료 시간 처리
            if violation['status'] == 'resolved' and violation.get('resolved_at'):
                end_time_str = violation['resolved_at']
                end_time = None
                
                for fmt in time_formats:
                    try:
                        end_time = datetime.strptime(end_time_str, fmt)
                        break
                    except ValueError:
                        continue
                
                if not end_time:
                    if '.' in end_time_str:
                        end_time_str = end_time_str.split('.')[0]
                        end_time = datetime.strptime(end_time_str, "%Y-%m-%d %H:%M:%S")
                    else:
                        end_time = datetime.now()
            else:
                end_time = datetime.now()
            
            duration = end_time - entry_time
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
            return {'formatted': '계산 오류', 'total_minutes': 0}
    
    def _determine_severity(self, violation: Dict) -> str:
        """위반 심각도 결정"""
        if violation.get('violation_14h_time'):
            return 'critical'
        elif violation.get('warning_7h_time'):
            return 'warning'
        elif violation.get('general_10m_time'):
            return 'general'
        return 'normal'
    
    def _calculate_statistics(self, cursor) -> Dict:
        """위반 통계 계산"""
        # 전체 통계
        cursor.execute('''
            SELECT 
                COUNT(*) as total,
                COUNT(CASE WHEN status = 'active' THEN 1 END) as active,
                COUNT(CASE WHEN status = 'resolved' THEN 1 END) as resolved,
                COUNT(CASE WHEN violation_14h_time IS NOT NULL THEN 1 END) as critical_count,
                COUNT(CASE WHEN warning_7h_time IS NOT NULL THEN 1 END) as warning_count,
                COUNT(CASE WHEN general_10m_time IS NOT NULL THEN 1 END) as general_count
            FROM violations
        ''')
        stats = dict(cursor.fetchone())
        
        # 오늘 통계
        today = datetime.now().strftime('%Y-%m-%d')
        cursor.execute('''
            SELECT COUNT(*) as today_count
            FROM violations
            WHERE DATE(created_at) = DATE(?)
        ''', (today,))
        stats['today'] = cursor.fetchone()['today_count']
        
        # 이번 주 통계
        week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
        cursor.execute('''
            SELECT COUNT(*) as week_count
            FROM violations
            WHERE DATE(created_at) >= DATE(?)
        ''', (week_ago,))
        stats['this_week'] = cursor.fetchone()['week_count']
        
        return stats
    
    def create_violation(self, violation_data: Dict) -> int:
        """새 위반 생성"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO violations (
                    client_id, parking_spot, license_plate, violation_type,
                    entry_time, entry_image, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                violation_data['client_id'],
                violation_data['parking_spot'],
                violation_data['license_plate'],
                violation_data['violation_type'],
                violation_data['entry_time'],
                violation_data.get('entry_image'),
                'active',
                datetime.now().isoformat()
            ))
            
            conn.commit()
            return cursor.lastrowid
    
    def update_violation(self, violation_id: int, update_data: Dict):
        """위반 정보 업데이트"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # 동적 쿼리 생성
            fields = []
            values = []
            
            for key, value in update_data.items():
                if key in ['warning_7h_time', 'warning_7h_image', 
                          'violation_14h_time', 'violation_14h_image',
                          'general_10m_time', 'general_10m_image',
                          'status', 'resolved_at', 'resolved_by', 'notes']:
                    fields.append(f"{key} = ?")
                    values.append(value)
            
            if fields:
                values.append(violation_id)
                query = f"UPDATE violations SET {', '.join(fields)} WHERE id = ?"
                cursor.execute(query, values)
                conn.commit()
    
    def resolve_violation(self, violation_id: int, resolved_by: str = 'system', notes: str = ''):
        """위반 해결 처리"""
        try:
            # 현재 시간을 ISO 형식으로 저장
            resolved_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            update_data = {
                'status': 'resolved',
                'resolved_at': resolved_time,
                'resolved_by': resolved_by,
                'notes': notes
            }
            
            self.update_violation(violation_id, update_data)
            logger.info(f"Violation {violation_id} resolved by {resolved_by} at {resolved_time}")
            
            return True
        except Exception as e:
            logger.error(f"Error resolving violation {violation_id}: {e}")
            return False
    
    def delete_violation(self, violation_id: int) -> bool:
        """위반 삭제"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM violations WHERE id = ?', (violation_id,))
            conn.commit()
            return cursor.rowcount > 0
    
    def get_violation_details(self, violation_id: int) -> Optional[Dict]:
        """특정 위반 상세 정보 조회"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM violations WHERE id = ?', (violation_id,))
            row = cursor.fetchone()
            
            if row:
                violation = dict(row)
                violation['duration'] = self._calculate_violation_duration(violation)
                violation['severity'] = self._determine_severity(violation)
                return violation
            
            return None
    
    def export_violations_csv(self, violations: List[Dict]) -> str:
        """위반 데이터를 CSV 형식으로 변환"""
        if not violations:
            return ""
        
        headers = [
            'ID', '차량번호', '주차면', '클라이언트', '위반유형',
            '입차시간', '상태', '생성일시', '해결일시'
        ]
        
        rows = []
        for v in violations:
            violation_type = '알 수 없음'
            if v.get('violation_14h_time'):
                violation_type = '14시간 초과'
            elif v.get('warning_7h_time'):
                violation_type = '7시간 경고'
            elif v.get('general_10m_time'):
                violation_type = '일반차량 위반'
            
            rows.append([
                v['id'],
                v['license_plate'],
                v['parking_spot'],
                v['client_id'],
                violation_type,
                v['entry_time'],
                v['status'],
                v['created_at'],
                v.get('resolved_at', '')
            ])
        
        csv_content = ','.join(headers) + '\n'
        for row in rows:
            csv_content += ','.join(str(cell) for cell in row) + '\n'
        
        return csv_content
    
    def get_active_violations_summary(self) -> List[Dict]:
        """활성 위반 요약 정보 (실시간 모니터링용)"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT 
                    v.*,
                    CAST((julianday('now') - julianday(entry_time)) * 24 * 60 AS INTEGER) as current_duration_minutes
                FROM violations v
                WHERE status = 'active'
                ORDER BY 
                    CASE 
                        WHEN violation_14h_time IS NOT NULL THEN 1
                        WHEN warning_7h_time IS NOT NULL THEN 2
                        WHEN general_10m_time IS NOT NULL THEN 3
                        ELSE 4
                    END,
                    created_at DESC
            ''')
            
            violations = []
            for row in cursor.fetchall():
                violation = dict(row)
                violation['severity'] = self._determine_severity(violation)
                violations.append(violation)
            
            return violations