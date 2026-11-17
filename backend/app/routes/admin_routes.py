"""
运维管理：远程重启后端 / 边缘 Agent / 主机电源（客户管理员、服务商）
"""
import os
import secrets
import threading
import time
import uuid
from datetime import datetime
from flask import Blueprint, jsonify, current_app, request
from app.middleware.auth import token_required, role_required, get_token_payload
from app.extensions import db
from app.models.edge_node import EdgeNode
from app.models.setting import Setting
from app.services.mqtt_service import mqtt_service

admin_bp = Blueprint('admin', __name__)

_backend_restart_lock = threading.Lock()
_backend_restart_pending = False


def _integration_api_keys(settings):
    config = settings.config if isinstance(settings.config, dict) else {}
    keys = config.get('integration_api_keys')
    return [
        item for item in keys
        if isinstance(item, dict)
        and isinstance(item.get('id'), str)
        and isinstance(item.get('key'), str)
        and item.get('key')
    ] if isinstance(keys, list) else []


@admin_bp.route('/api/admin/integration-api-keys', methods=['GET'])
@token_required
@role_required('customer', 'vendor')
def list_integration_api_keys():
    """列出第三方告警 API Keys；仅管理员可见，密钥按用户要求明文存储和显示。"""
    try:
        settings = Setting.query.first()
        keys = _integration_api_keys(settings) if settings else []
        return jsonify({'items': keys})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Failed to list third-party API keys')
        return jsonify({'error': '获取 API Key 失败'}), 500


@admin_bp.route('/api/admin/integration-api-keys', methods=['POST'])
@token_required
@role_required('customer', 'vendor')
def create_integration_api_key():
    """生成一条第三方告警 API Key。"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '请求体必须为 JSON 对象'}), 400

    name = data.get('name')
    if not isinstance(name, str) or not name.strip():
        return jsonify({'error': '请填写 API Key 名称'}), 400
    name = name.strip()
    if len(name) > 80:
        return jsonify({'error': 'API Key 名称不能超过 80 个字符'}), 400

    try:
        settings = Setting.query.first()
        if settings is None:
            settings = Setting()
            db.session.add(settings)
            db.session.flush()

        keys = _integration_api_keys(settings)
        if len(keys) >= 100:
            db.session.rollback()
            return jsonify({'error': 'API Key 数量已达上限（100）'}), 400

        payload = get_token_payload() or {}
        api_key = {
            'id': uuid.uuid4().hex,
            'name': name,
            'key': secrets.token_urlsafe(32),
            'created_at': datetime.now().isoformat(),
            'created_by': (payload.get('user') or '')[:64],
        }
        settings.update({'integration_api_keys': keys + [api_key]})
        db.session.commit()
        current_app.logger.warning(
            'Third-party API key created id=%s by user=%s',
            api_key['id'],
            api_key['created_by'],
        )
        return jsonify(api_key), 201
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Failed to create third-party API key')
        return jsonify({'error': '创建 API Key 失败'}), 500


@admin_bp.route('/api/admin/integration-api-keys/<string:key_id>', methods=['DELETE'])
@token_required
@role_required('customer', 'vendor')
def delete_integration_api_key(key_id):
    """撤销指定第三方告警 API Key。"""
    try:
        settings = Setting.query.first()
        if settings is None:
            return jsonify({'error': 'API Key 不存在'}), 404

        keys = _integration_api_keys(settings)
        remaining = [item for item in keys if item.get('id') != key_id]
        if len(remaining) == len(keys):
            db.session.rollback()
            return jsonify({'error': 'API Key 不存在'}), 404

        settings.update({'integration_api_keys': remaining})
        db.session.commit()
        payload = get_token_payload() or {}
        current_app.logger.warning(
            'Third-party API key revoked id=%s by user=%s',
            key_id,
            payload.get('user'),
        )
        return jsonify({'message': 'API Key 已撤销'})
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Failed to revoke third-party API key')
        return jsonify({'error': '删除 API Key 失败'}), 500


@admin_bp.route('/api/admin/restart-backend', methods=['POST'])
@token_required
@role_required('customer')
def restart_backend():
    """
    重启管理平台后端进程。
    Docker Compose 下 PID1 退出后会由 restart: unless-stopped 自动拉起。
    本地 python run.py 开发模式不会自动拉起，需手动再启。
    """
    global _backend_restart_pending

    if not _backend_restart_lock.acquire(blocking=False):
        return jsonify({'error': 'Restart already in progress'}), 409

    try:
        if _backend_restart_pending:
            return jsonify({'error': 'Restart already in progress'}), 409
        _backend_restart_pending = True

        payload = get_token_payload() or {}
        current_app.logger.warning(
            "Backend restart requested by user=%s role=%s",
            payload.get('user'),
            payload.get('role'),
        )

        app = current_app._get_current_object()

        def _exit_soon():
            time.sleep(1.2)
            try:
                app.logger.warning("Exiting process for backend restart")
            except Exception:
                pass
            os._exit(0)

        threading.Thread(target=_exit_soon, daemon=True).start()
        return jsonify({
            'message': 'Backend is restarting',
            'hint': 'Docker 部署约数秒后自动恢复；开发环境请手动重启后端进程。',
        })
    finally:
        _backend_restart_lock.release()


@admin_bp.route('/api/nodes/<int:node_id>/restart', methods=['POST'])
@token_required
@role_required('customer', 'vendor')
def restart_edge_node(node_id):
    """通过 MQTT 通知边缘 Agent 优雅退出；Docker Compose restart: unless-stopped 自动拉起。"""
    node = EdgeNode.query.get(node_id)
    if not node:
        return jsonify({'error': 'Node not found'}), 404

    reason = (request.get_json(silent=True) or {}).get('reason') or 'admin'
    payload = get_token_payload() or {}
    current_app.logger.warning(
        "Edge agent restart requested node_id=%s mac=%s by user=%s reason=%s",
        node.id,
        node.mac_address,
        payload.get('user'),
        reason,
    )

    try:
        mqtt_service.publish_agent_restart(node.mac_address, reason=reason)
    except Exception as e:
        current_app.logger.error(f"Failed to publish agent restart: {e}")
        return jsonify({'error': f'Failed to publish restart command: {e}'}), 500

    return jsonify({
        'message': f'Restart command sent to {node.name}',
        'node_id': node.id,
        'mac_address': node.mac_address,
        'hint': '边缘端需用 Docker Compose（restart: unless-stopped）运行，进程退出后会自动拉起。',
    })


@admin_bp.route('/api/nodes/<int:node_id>/power', methods=['POST'])
@token_required
@role_required('customer', 'vendor')
def power_edge_node(node_id):
    """边缘主机电源：reboot / shutdown 经 MQTT 下发；wake 由平台发送 WoL 魔术包。"""
    node = EdgeNode.query.get(node_id)
    if not node:
        return jsonify({'error': 'Node not found'}), 404

    body = request.get_json(silent=True) or {}
    action = (body.get('action') or '').strip().lower()
    reason = body.get('reason') or 'admin'
    payload = get_token_payload() or {}

    if action not in ('reboot', 'shutdown', 'wake'):
        return jsonify({'error': 'action 须为 reboot / shutdown / wake'}), 400

    current_app.logger.warning(
        "Edge power action=%s node_id=%s mac=%s by user=%s reason=%s",
        action,
        node.id,
        node.mac_address,
        payload.get('user'),
        reason,
    )

    if action == 'wake':
        from app.utils.wol import send_wol
        try:
            result = send_wol(node.mac_address, node.ip_address)
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except Exception as e:
            current_app.logger.error(f"WoL failed: {e}")
            return jsonify({'error': f'发送唤醒包失败: {e}'}), 500
        return jsonify({
            'message': f'已向 {node.name} 发送网络唤醒',
            'node_id': node.id,
            'mac_address': result.get('mac') or node.mac_address,
            'hint': '请确认网卡已开启 WOL，且平台与盒子在同一二层网络；约 1～2 分钟后看节点是否上线。',
        })

    try:
        mqtt_service.publish_agent_power(node.mac_address, action, reason=reason)
    except Exception as e:
        current_app.logger.error(f"Failed to publish agent power: {e}")
        return jsonify({'error': f'下发电源指令失败: {e}'}), 500

    labels = {'reboot': '重启', 'shutdown': '关机'}
    return jsonify({
        'message': f'{labels[action]}指令已下发到 {node.name}',
        'node_id': node.id,
        'mac_address': node.mac_address,
        'hint': '边缘 Docker 需 privileged + pid: host，才能重启/关闭宿主机。',
    })
