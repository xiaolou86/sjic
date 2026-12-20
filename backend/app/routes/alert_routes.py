"""
告警管理路由蓝图
"""
import csv
import hmac
import io
import os
import zipfile
from datetime import datetime
from functools import wraps

from flask import Blueprint, jsonify, request, send_from_directory, Response, current_app
from sqlalchemy import or_
from app.extensions import db, socketio
from app.models import Alert, Camera, Setting
from app.models.alert import ALERT_REVIEW_STATUSES
from app.middleware.auth import token_required, get_token_payload
from app.utils.algorithm_catalog import label_for_alert_type
from app.utils.alert_images import alert_file_path, companion_raw_rel, delete_stored_images, safe_relative

alert_bp = Blueprint('alert', __name__)


def _parse_dt(value):
    """解析查询时间参数，支持 ISO / datetime-local 常见格式。"""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = text.replace('Z', '+00:00')
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _alert_to_client(alert):
    data = alert.to_dict()
    data['alert_type_label'] = label_for_alert_type(alert.alert_type)
    return data


def third_party_api_key_required(f):
    """Authenticate external integrations using the dedicated X-API-Key header."""
    @wraps(f)
    def decorated(*args, **kwargs):
        settings = Setting.query.first()
        integration_keys = []
        if settings and isinstance(settings.config, dict):
            stored_keys = settings.config.get('integration_api_keys')
            if isinstance(stored_keys, list):
                integration_keys = [
                    item.get('key')
                    for item in stored_keys
                    if isinstance(item, dict)
                    and isinstance(item.get('key'), str)
                    and item.get('key')
                ]

        if not integration_keys:
            return jsonify({'error': '第三方接口尚未配置 API Key'}), 503

        provided_key = request.headers.get('X-API-Key', '')
        provided_bytes = provided_key.encode('utf-8')
        if not provided_key or not any(
            hmac.compare_digest(provided_bytes, key.encode('utf-8'))
            for key in integration_keys
        ):
            return jsonify({'error': 'API Key 无效或缺失'}), 401

        return f(*args, **kwargs)

    return decorated


EXPORT_LIMIT = 1000


def _alert_query_from_args(source=None):
    """按关键字、时间段、处理状态过滤告警。"""
    source = request.args if source is None else source
    keyword = (source.get('keyword') or source.get('q') or '').strip()
    start = _parse_dt(source.get('start') or source.get('start_time'))
    end = _parse_dt(source.get('end') or source.get('end_time'))
    review_status = (source.get('review_status') or source.get('status') or '').strip()

    query = Alert.query.outerjoin(Camera)

    if keyword:
        like = f'%{keyword}%'
        query = query.filter(or_(
            Alert.alert_type.ilike(like),
            Alert.message.ilike(like),
            Camera.name.ilike(like),
            Alert.camera_name.ilike(like),
            Alert.node_name.ilike(like),
            Alert.review_note.ilike(like),
        ))
    if start is not None:
        query = query.filter(Alert.timestamp >= start)
    if end is not None:
        query = query.filter(Alert.timestamp <= end)
    if review_status and review_status != 'all':
        if review_status == 'pending':
            query = query.filter(or_(
                Alert.review_status == 'pending',
                Alert.review_status.is_(None),
            ))
        else:
            query = query.filter(Alert.review_status == review_status)

    return query.order_by(Alert.timestamp.desc())


def _image_filename(alert):
    """告警图片在 ALERT_FOLDER 下的相对路径。旧数据是文件名，新数据带小时目录。"""
    return safe_relative(alert.image_url)


@alert_bp.route('/api/alerts', methods=['GET'])
@token_required
def get_alerts():
    """
    获取告警记录
    ---
    tags:
      - 告警管理 (Alerts)
    summary: 分页获取告警列表（支持关键字、时间段、处理状态）
    security:
      - APIKeyHeader: []
    parameters:
      - name: page
        in: query
        type: integer
        description: 页码，默认 1
      - name: per_page
        in: query
        type: integer
        description: 每页数量，默认 10
      - name: keyword
        in: query
        type: string
        description: 关键字（摄像头名/类型/说明模糊匹配）
      - name: start
        in: query
        type: string
        description: 开始时间
      - name: end
        in: query
        type: string
        description: 结束时间
      - name: review_status
        in: query
        type: string
        description: pending / confirmed / false_positive
    responses:
      200:
        description: 告警列表和分页信息
    """
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)

        pagination = _alert_query_from_args().paginate(
            page=page,
            per_page=per_page,
            error_out=False
        )

        return jsonify({
            'items': [_alert_to_client(alert) for alert in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error getting alerts: {str(e)}")
        return jsonify({'error': str(e)}), 500


@alert_bp.route('/api/alerts/<int:alert_id>/review', methods=['PATCH', 'POST'])
@token_required
def review_alert(alert_id):
    """
    告警确认：属实 / 误报 / 重置为待确认
    """
    try:
        alert = Alert.query.get_or_404(alert_id)
        data = request.json or {}
        status = (data.get('review_status') or data.get('status') or '').strip()
        if status not in ALERT_REVIEW_STATUSES:
            return jsonify({
                'error': '无效的处理状态，请使用 pending / confirmed / false_positive'
            }), 400

        note = data.get('review_note')
        if note is not None:
            note = str(note).strip() or None

        payload = get_token_payload() or {}
        reviewer = payload.get('user') or 'admin'

        alert.review_status = status
        alert.review_note = note
        if status == 'pending':
            alert.reviewed_by = None
            alert.reviewed_at = None
            alert.review_note = note
        else:
            alert.reviewed_by = reviewer
            alert.reviewed_at = datetime.now()

        db.session.commit()
        return jsonify(_alert_to_client(alert))
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error reviewing alert: {str(e)}")
        return jsonify({'error': str(e)}), 500


@alert_bp.route('/api/integration/alerts', methods=['GET'])
@third_party_api_key_required
def get_integration_alerts():
    """
    第三方分页查询告警
    ---
    tags:
      - 第三方告警接口 (Third-party Alerts)
    summary: 分页查询告警
    description: 使用 X-API-Key 请求头认证。API Key 可在系统设置中创建和撤销。
    security:
      - ThirdPartyApiKey: []
    parameters:
      - name: page
        in: query
        type: integer
        default: 1
        minimum: 1
        description: 页码，从 1 开始
      - name: per_page
        in: query
        type: integer
        default: 20
        minimum: 1
        maximum: 100
        description: 每页数量，范围 1–100
      - name: keyword
        in: query
        type: string
        description: 按节点名、摄像头名、告警类型、告警说明或确认备注模糊查询
      - name: start
        in: query
        type: string
        description: 起始时间，支持 ISO 8601 或 YYYY-MM-DD
      - name: end
        in: query
        type: string
        description: 截止时间，支持 ISO 8601 或 YYYY-MM-DD
      - name: review_status
        in: query
        type: string
        enum: [pending, confirmed, false_positive, all]
        description: 确认状态过滤
    responses:
      200:
        description: 告警列表和分页信息
        schema:
          type: object
          properties:
            items:
              type: array
              items:
                type: object
                properties:
                  id:
                    type: integer
                  camera_id:
                    type: integer
                    x-nullable: true
                  camera_name:
                    type: string
                  node_name:
                    type: string
                  alert_type:
                    type: string
                  confidence:
                    type: number
                    x-nullable: true
                  image_url:
                    type: string
                    x-nullable: true
                  message:
                    type: string
                    x-nullable: true
                  timestamp:
                    type: string
                    format: date-time
                  review_status:
                    type: string
                    enum: [pending, confirmed, false_positive]
                  reviewed_by:
                    type: string
                    x-nullable: true
                  reviewed_at:
                    type: string
                    format: date-time
                    x-nullable: true
                  review_note:
                    type: string
                    x-nullable: true
                  alert_type_label:
                    type: string
            total:
              type: integer
            pages:
              type: integer
            current_page:
              type: integer
      400:
        description: 分页参数无效
      401:
        description: API Key 缺失或无效
      503:
        description: 尚未创建第三方 API Key
    """
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    if page < 1:
        return jsonify({'error': 'page 必须大于等于 1'}), 400
    if per_page < 1 or per_page > 100:
        return jsonify({'error': 'per_page 必须在 1 到 100 之间'}), 400

    try:
        pagination = _alert_query_from_args().paginate(
            page=page,
            per_page=per_page,
            max_per_page=100,
            error_out=False,
        )
        return jsonify({
            'items': [_alert_to_client(alert) for alert in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page,
        })
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error getting integration alerts')
        return jsonify({'error': '获取告警失败'}), 500


@alert_bp.route('/api/integration/alerts/<int:alert_id>/review', methods=['PATCH', 'POST'])
@third_party_api_key_required
def review_integration_alert(alert_id):
    """
    第三方确认告警
    ---
    tags:
      - 第三方告警接口 (Third-party Alerts)
    summary: 将告警标记为属实或误报
    description: 使用 X-API-Key 请求头认证。仅支持 confirmed（属实）和 false_positive（误报）。
    security:
      - ThirdPartyApiKey: []
    parameters:
      - name: alert_id
        in: path
        type: integer
        required: true
        description: 告警 ID
      - name: body
        in: body
        required: true
        schema:
          type: object
          required:
            - review_status
          properties:
            review_status:
              type: string
              enum: [confirmed, false_positive]
              description: 确认结果
            review_note:
              type: string
              x-nullable: true
              description: 可选备注；省略时保留原备注，空字符串或 null 清除备注
    responses:
      200:
        description: 更新后的告警记录
        schema:
          type: object
          properties:
            id:
              type: integer
            review_status:
              type: string
              enum: [confirmed, false_positive]
            reviewed_by:
              type: string
              example: third_party
            reviewed_at:
              type: string
              format: date-time
            review_note:
              type: string
              x-nullable: true
      400:
        description: 请求体或确认状态无效
      401:
        description: API Key 缺失或无效
      404:
        description: 告警不存在
      503:
        description: 尚未创建第三方 API Key
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '请求体必须为 JSON 对象'}), 400

    status = data.get('review_status') or data.get('status') or ''
    if status not in ('confirmed', 'false_positive'):
        return jsonify({
            'error': '无效的处理状态，请使用 confirmed / false_positive',
        }), 400

    if 'review_note' in data:
        note = data['review_note']
        if note is not None and not isinstance(note, str):
            return jsonify({'error': 'review_note 必须是字符串或 null'}), 400
        if note is not None:
            note = note.strip() or None
        if note and len(note) > 2000:
            return jsonify({'error': 'review_note 不能超过 2000 个字符'}), 400
    else:
        note = None

    try:
        alert = Alert.query.get(alert_id)
        if alert is None:
            return jsonify({'error': '告警不存在'}), 404

        alert.review_status = status
        if 'review_note' in data:
            alert.review_note = note
        alert.reviewed_by = 'third_party'
        alert.reviewed_at = datetime.now()

        db.session.commit()
        return jsonify(_alert_to_client(alert))
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error reviewing integration alert')
        return jsonify({'error': '确认告警失败'}), 500


def _export_ids():
    """只导出调用方明确勾选的记录，避免把整次查询（含其他页）全部打包。"""
    raw = []
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        raw = data.get('ids') or []
    else:
        text = (request.args.get('ids') or '').strip()
        raw = [part for part in text.split(',') if part.strip()] if text else []
    if isinstance(raw, str):
        raw = [part for part in raw.split(',') if part.strip()]
    ids = []
    seen = set()
    for item in raw:
        try:
            alert_id = int(item)
        except (TypeError, ValueError):
            continue
        if alert_id <= 0 or alert_id in seen:
            continue
        seen.add(alert_id)
        ids.append(alert_id)
        if len(ids) >= 500:
            break
    return ids


@alert_bp.route('/api/alerts/export', methods=['GET', 'POST'])
@token_required
def export_alerts():
    """
    导出告警日志（含带框图和原图）为 ZIP：alerts.csv + images/
    ids：只导出勾选记录。scope=query：导出当前筛选条件下的全部结果（跨页）。
    """
    try:
        body = request.get_json(silent=True) or {}
        export_query = (
            (request.method == 'POST' and body.get('scope') == 'query')
            or request.args.get('scope') == 'query'
        )
        if export_query:
            source = body if request.method == 'POST' else request.args
            query = _alert_query_from_args(source)
            matched = query.count()
            if matched == 0:
                return jsonify({'error': '没有找到可导出的告警记录'}), 404
            if matched > EXPORT_LIMIT:
                return jsonify({
                    'error': f'查询结果共 {matched} 条，超过单次导出上限 {EXPORT_LIMIT} 条，请缩小时间范围后再导出'
                }), 400
            alerts = query.limit(EXPORT_LIMIT).all()
        else:
            ids = _export_ids()
            if not ids:
                return jsonify({'error': '请先勾选要导出的告警记录'}), 400
            alerts = (
                Alert.query.outerjoin(Camera)
                .filter(Alert.id.in_(ids))
                .order_by(Alert.timestamp.desc())
                .all()
            )
            if not alerts:
                return jsonify({'error': '没有找到可导出的告警记录'}), 404
        alert_folder = current_app.config['ALERT_FOLDER']

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            csv_buf = io.StringIO()
            writer = csv.writer(csv_buf)
            writer.writerow([
                'id', 'timestamp', 'camera_id', 'camera_name', 'node_name', 'task_name',
                'alert_type', 'alert_type_label', 'message', 'confidence',
                'review_status', 'reviewed_by', 'reviewed_at', 'review_note',
                'image_file', 'raw_image_file'
            ])

            for alert in alerts:
                filename = _image_filename(alert)
                archived_name = ''
                raw_archived_name = ''
                if filename:
                    src = alert_file_path(alert_folder, filename)
                    if src and os.path.isfile(src):
                        archived_name = f'{alert.id}_{os.path.basename(src)}'
                        zf.write(src, arcname=f'images/{archived_name}')
                    raw_rel = companion_raw_rel(filename)
                    raw_src = alert_file_path(alert_folder, raw_rel) if raw_rel else None
                    if raw_src and os.path.isfile(raw_src):
                        raw_archived_name = f'{alert.id}_{os.path.basename(raw_src)}'
                        zf.write(raw_src, arcname=f'images/{raw_archived_name}')

                camera_name = alert.camera.name if alert.camera else (alert.camera_name or '')
                writer.writerow([
                    alert.id,
                    alert.timestamp.isoformat() if alert.timestamp else '',
                    alert.camera_id,
                    camera_name,
                    alert.to_dict().get('node_name') or '',
                    alert.to_dict().get('task_name') or '',
                    alert.alert_type or '',
                    label_for_alert_type(alert.alert_type),
                    alert.message or '',
                    alert.confidence if alert.confidence is not None else '',
                    alert.review_status or 'pending',
                    alert.reviewed_by or '',
                    alert.reviewed_at.isoformat() if alert.reviewed_at else '',
                    alert.review_note or '',
                    archived_name,
                    raw_archived_name,
                ])

            zf.writestr('alerts.csv', csv_buf.getvalue().encode('utf-8-sig'))

        payload = buf.getvalue()
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'alerts_export_{stamp}.zip'
        return Response(
            payload,
            mimetype='application/zip',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': str(len(payload)),
            },
        )
    except Exception as e:
        current_app.logger.error(f"Error exporting alerts: {str(e)}")
        return jsonify({'error': str(e)}), 500


@alert_bp.route('/api/alerts', methods=['POST'])
@token_required
def create_alert():
    """
    创建新告警 (后端直接调用，非常规使用)
    ---
    tags:
      - 告警管理 (Alerts)
    summary: 手动创建告警
    security:
      - APIKeyHeader: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          properties:
            camera_id:
              type: integer
            alert_type:
              type: string
            confidence:
              type: number
            image_url:
              type: string
            message:
              type: string
    responses:
      201:
        description: 创建成功
    """
    data = request.json

    camera = Camera.query.get(data['camera_id'])
    if not camera:
        return jsonify({'error': 'Camera not found'}), 404

    alert = Alert(
        camera_id=data['camera_id'],
        camera_name=camera.name,
        alert_type=data['alert_type'],
        confidence=data.get('confidence'),
        image_url=data.get('image_url'),
        message=data.get('message'),
        review_status='pending',
    )

    db.session.add(alert)
    db.session.commit()

    socketio.emit('new_alert', _alert_to_client(alert))

    return jsonify(_alert_to_client(alert)), 201


@alert_bp.route('/api/alerts/<int:alert_id>', methods=['DELETE'])
@token_required
def delete_alert(alert_id):
    """
    删除告警记录
    ---
    tags:
      - 告警管理 (Alerts)
    summary: 删除指定告警
    security:
      - APIKeyHeader: []
    parameters:
      - name: alert_id
        in: path
        type: integer
        required: true
        description: 告警ID
    responses:
      204:
        description: 删除成功
    """
    alert = Alert.query.get_or_404(alert_id)
    image_url = alert.image_url
    db.session.delete(alert)
    db.session.commit()
    try:
        delete_stored_images(
            current_app.config['ALERT_FOLDER'],
            image_url,
            log=lambda message: current_app.logger.warning('%s', message),
        )
    except Exception as exc:
        current_app.logger.error(f"Error deleting alert image: {exc}")
    return '', 204


@alert_bp.route('/api/alerts/images/<path:filename>')
def get_alert_image(filename):
    """
    获取告警图片
    ---
    tags:
      - 告警管理 (Alerts)
    summary: 下载或查看告警图片
    parameters:
      - name: filename
        in: path
        type: string
        required: true
        description: 图片文件名
    responses:
      200:
        description: 成功返回图片流
      404:
        description: 图片未找到
    """
    try:
        rel = safe_relative(filename)
        if not rel:
            return jsonify({'error': 'Image not found'}), 404
        base = os.path.basename(rel)
        stem, _ext = os.path.splitext(base)
        if stem.endswith('_raw'):
            return jsonify({'error': 'Image not found'}), 404
        return send_from_directory(current_app.config['ALERT_FOLDER'], rel)
    except Exception as e:
        current_app.logger.error(f"Error getting alert image: {str(e)}")
        return jsonify({'error': str(e)}), 404
