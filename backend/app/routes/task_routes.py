"""
任务管理路由蓝图
"""
from flask import Blueprint, jsonify, request, current_app
from app.extensions import db
from app.models import Task, Algorithm, EdgeNode
from app.middleware.auth import token_required
from app.middleware.license_guard import REASON_MESSAGES
from app.utils.calibration import get_calibration_image
from app.services.license_service import license_service

task_bp = Blueprint('task', __name__)


def _is_algorithm_published(algorithm):
    schema = algorithm.parameter_schema or {}
    publish_meta = schema.get('publish_meta', {})
    return bool(publish_meta.get('published', False))


def _blank_id(value):
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def _normalize_task_confidence(data, default_if_missing=False):
    if 'confidence' not in data:
        if default_if_missing:
            data['confidence'] = 0.5
        return
    try:
        confidence = float(data['confidence'])
    except (TypeError, ValueError):
        confidence = 0.5
    data['confidence'] = 0.5 if confidence <= 0.2 else confidence


def _normalize_binding_ids(data):
    for key in ('algorithm_id', 'od_algorithm_id', 'pose_algorithm_id'):
        if key in data:
            data[key] = _blank_id(data[key])


def _validate_node_camera_binding(data, existing=None):
    node_id = data.get('edge_node_id', existing.edge_node_id if existing else None)
    camera_id = data.get('cameraId', existing.cameraId if existing else None)
    if node_id in (None, '') or camera_id in (None, ''):
        return None

    try:
        node_id = int(node_id)
        camera_id = int(camera_id)
    except (TypeError, ValueError):
        return jsonify({'error': '节点或视频源编号无效'}), 400
    if 'edge_node_id' in data:
        data['edge_node_id'] = node_id
    if 'cameraId' in data:
        data['cameraId'] = camera_id

    node = EdgeNode.query.get(node_id)
    if not node:
        return jsonify({'error': '所选算力节点不存在'}), 400

    bound_ids = set()
    if isinstance(node.bound_cameras, list):
        for value in node.bound_cameras:
            try:
                bound_ids.add(int(value))
            except (TypeError, ValueError):
                continue
    if camera_id not in bound_ids:
        return jsonify({'error': '所选视频源未绑定到该节点，请先在节点管理中绑定'}), 400
    return None


def _check_published_algorithm(algorithm_id, expected_engine=None):
    """返回 (algorithm, error_response)。algorithm_id 为空时两者都是 None。"""
    if not algorithm_id:
        return None, None
    algorithm = Algorithm.query.get(algorithm_id)
    if not algorithm:
        return None, (jsonify({'error': '算法不存在'}), 400)
    if not _is_algorithm_published(algorithm):
        return None, (jsonify({'error': '算法尚未发布，请先在算法管理中发布'}), 400)
    if algorithm.is_system_template():
        return None, (jsonify({
            'error': '不能使用系统模板创建任务，请使用从模板派生并已发布的算法实例',
        }), 400)
    algorithm.ensure_catalog_schema(persist=True)
    from app.utils.algorithm_catalog import engine_needs_model
    engine = algorithm.resolved_engine()
    if expected_engine and engine != expected_engine:
        label = '目标检测' if expected_engine == 'object_detection' else '姿态'
        return None, (jsonify({'error': f'绑定的算法不是{label}算法'}), 400)
    if engine_needs_model(engine) and not algorithm.model_id:
        return None, (jsonify({'error': '算法未绑定模型，请先在算法编辑中绑定模型并发布'}), 400)
    allowed, deny_reason = license_service.is_algorithm_allowed(algorithm.type)
    if not allowed:
        return None, (jsonify({
            'error': REASON_MESSAGES.get(deny_reason, deny_reason or '当前授权不允许使用该算法'),
        }), 403)
    return algorithm, None


def _apply_exam_or_single(data, existing=None):
    """
    混合任务：algorithm_id 为空，od/pose 至少一个。
    单算法任务：沿用 algorithm_id。
    返回 (error_response or None)。
    """
    from app.utils.exam_task import (
        classes_outside_allowlist,
        missing_detection_class,
        sanitize_exam_params,
        strip_dropped_pose_behaviors,
        validate_scene_bindings,
    )

    od_id = data.get('od_algorithm_id', getattr(existing, 'od_algorithm_id', None) if existing else None)
    pose_id = data.get('pose_algorithm_id', getattr(existing, 'pose_algorithm_id', None) if existing else None)
    algorithm_id = data.get('algorithm_id', getattr(existing, 'algorithm_id', None) if existing else None)
    if 'od_algorithm_id' in data:
        od_id = data['od_algorithm_id']
    if 'pose_algorithm_id' in data:
        pose_id = data['pose_algorithm_id']
    if 'algorithm_id' in data:
        algorithm_id = data['algorithm_id']

    if od_id or pose_id:
        if algorithm_id:
            return (jsonify({'error': '混合任务不要再绑定单个算法'}), 400)
        od_algorithm, err = _check_published_algorithm(od_id, 'object_detection')
        if err:
            return err
        _, err = _check_published_algorithm(pose_id, 'pose_behavior')
        if err:
            return err
        params = sanitize_exam_params(data.get('algorithm_parameters') or (existing.algorithm_parameters if existing else {}) or {})
        allowed_ids = list(od_algorithm.labels or []) if od_algorithm is not None else []
        scene_err = validate_scene_bindings(params, od_id, pose_id, allowed_class_ids=allowed_ids)
        if scene_err:
            return (jsonify({'error': scene_err}), 400)
        data['algorithm_id'] = None
        data['od_algorithm_id'] = od_id
        data['pose_algorithm_id'] = pose_id
        data['algorithm_parameters'] = params
        return None

    if not algorithm_id:
        return (jsonify({'error': '请选择要绑定的算法'}), 400)
    algorithm, err = _check_published_algorithm(algorithm_id)
    if err:
        return err
    data['algorithm_id'] = algorithm_id
    data['od_algorithm_id'] = None
    data['pose_algorithm_id'] = None

    params = dict(data.get('algorithm_parameters') or {})
    defaults = (algorithm.parameter_schema or {}).get('default_task_params') or {}
    if defaults and not existing:
        merged = dict(defaults)
        merged.update(params)
        if not params.get('rules') and defaults.get('rules'):
            merged['rules'] = defaults['rules']
        if not params.get('behaviors') and defaults.get('behaviors'):
            merged['behaviors'] = defaults['behaviors']
        data['algorithm_parameters'] = merged
        params = merged
    if algorithm.resolved_engine() == 'pose_behavior':
        params = strip_dropped_pose_behaviors(params)
        data['algorithm_parameters'] = params
    if algorithm.resolved_engine() == 'object_detection':
        class_err = missing_detection_class(params.get('rules'))
        if class_err:
            return (jsonify({'error': class_err}), 400)
        class_err = classes_outside_allowlist(params.get('rules'), algorithm.labels or [])
        if class_err:
            return (jsonify({'error': class_err}), 400)
    return None


@task_bp.route('/api/tasks/edge/<mac_address>', methods=['GET'])
def get_edge_tasks(mac_address):
    """
    边缘设备启动时查询分配给自己的有效任务。
    面向边缘端提供，免去 @token_required 校验。
    """
    from app.models import EdgeNode
    node = EdgeNode.query.filter_by(mac_address=mac_address).first()
    if not node:
        return jsonify({"success": False, "error": "Node not found"}), 404
        
    tasks = Task.query.filter_by(edge_node_id=node.id).all()
    task_ids = [str(t.id) for t in tasks]
    return jsonify({"success": True, "valid_task_ids": task_ids}), 200


@task_bp.route('/api/tasks', methods=['GET'])
@token_required
def get_tasks():
    """
    获取所有检测任务 (供前端控制台使用)
    """
    # 也可以加上 query param 支持给前端过滤
    mac_address = request.args.get('mac_address')
    if mac_address:
        from app.models import EdgeNode
        node = EdgeNode.query.filter_by(mac_address=mac_address).first()
        if node:
            tasks = Task.query.filter_by(edge_node_id=node.id).all()
        else:
            tasks = []
    else:
        tasks = Task.query.all()
        
    return jsonify([task.to_dict() for task in tasks])


@task_bp.route('/api/tasks', methods=['POST'])
@token_required
def create_tasks():
    """
    创建检测任务
    ---
    tags:
      - 任务管理 (Tasks)
    summary: 新增算法与监控摄像头的绑定任务
    security:
      - APIKeyHeader: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
    responses:
      201:
        description: 任务创建成功
    """
    ok, reason = license_service.ensure_valid()
    if not ok:
        return jsonify({'error': REASON_MESSAGES.get(reason, reason or '授权无效')}), 403

    data = request.json or {}
    current_app.logger.info(f"Creating new task: {data}")

    # 任务不再接收 modelId，模型由 algorithm.model_id 决定
    data.pop('modelId', None)
    data.pop('algorithm_type', None)
    data.pop('algorithm_engine', None)
    data.pop('algorithm_camera_role', None)
    data.pop('pipeline', None)
    data.pop('warnings', None)
    data.pop('id', None)
    data.pop('created_at', None)
    data.pop('status', None)
    data.pop('run_status', None)
    data.pop('status_message', None)
    data.pop('is_scheduled', None)
    data.pop('notificationEnabled', None)
    data.pop('status_message', None)

    # 规范化时段：空串视为未设置
    for key in ('schedule_start', 'schedule_end'):
        if key in data and not str(data.get(key) or '').strip():
            data[key] = None
        elif key in data and data[key] is not None:
            data[key] = str(data[key]).strip()
    if data.get('schedule_start') and data.get('schedule_end'):
        data.setdefault('schedule_paused', False)

    _normalize_task_confidence(data, default_if_missing=True)
    _normalize_binding_ids(data)
    node_camera_err = _validate_node_camera_binding(data)
    if node_camera_err:
        return node_camera_err
    bind_err = _apply_exam_or_single(data)
    if bind_err:
        current_app.logger.warning(f"Create task rejected: {bind_err[0].get_json()}")
        return bind_err

    try:
        task = Task(**data)
        task.save_calibration_image()
        db.session.add(task)
        db.session.commit()
        current_app.logger.info(f"Task created successfully: id={task.id} name={task.name}")
        body = task.to_dict()
        from app.utils.exam_task import camera_pipeline_warnings
        warnings = camera_pipeline_warnings(task.cameraId, exclude_task_id=task.id)
        if warnings:
            body['warnings'] = warnings
        return jsonify(body), 201
    except Exception as e:
        current_app.logger.error(f"Error creating task: {str(e)}", exc_info=True)
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@task_bp.route('/api/tasks/<int:task_id>', methods=['PUT'])
@token_required
def update_tasks(task_id):
    """
    更新检测任务参数
    ---
    tags:
      - 任务管理 (Tasks)
    summary: 更新任务（支持 AI 标注画框与置信度等）
    security:
      - APIKeyHeader: []
    parameters:
      - name: task_id
        in: path
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
    responses:
      200:
        description: 任务更新成功
    """
    try:
      ok, reason = license_service.ensure_valid()
      if not ok:
        return jsonify({'error': REASON_MESSAGES.get(reason, reason or '授权无效')}), 403

      data = request.json or {}
      # 任务更新忽略 modelId，模型由算法绑定决定
      data.pop('modelId', None)
      data.pop('is_scheduled', None)
      data.pop('algorithm_type', None)
      data.pop('algorithm_engine', None)
      data.pop('pipeline', None)
      data.pop('warnings', None)
      data.pop('created_at', None)
      data.pop('id', None)
      data.pop('notificationEnabled', None)

      for key in ('schedule_start', 'schedule_end'):
        if key in data and not str(data.get(key) or '').strip():
          data[key] = None
        elif key in data and data[key] is not None:
          data[key] = str(data[key]).strip()

      task = Task.query.get_or_404(task_id)

      _normalize_task_confidence(data)
      _normalize_binding_ids(data)
      node_camera_err = _validate_node_camera_binding(data, existing=task)
      if node_camera_err:
        return node_camera_err
      bind_err = _apply_exam_or_single(data, existing=task)
      if bind_err:
        return bind_err

      for key, value in data.items():
        if hasattr(task, key):
          setattr(task, key, value)

      task.save_calibration_image()
      db.session.add(task)  # 确保对象被跟踪
      db.session.commit()

      current_app.logger.info(f"Task updated successfully: {task.to_dict()}")
      return jsonify(task.to_dict())

    except Exception as e:
      current_app.logger.error(f"Error updating task: {str(e)}")
      db.session.rollback()
      return jsonify({'error': str(e)}), 500


@task_bp.route('/api/tasks/<int:task_id>', methods=['DELETE'])
@token_required
def delete_tasks(task_id):
    """
    删除任务
    ---
    tags:
      - 任务管理 (Tasks)
    summary: 删除关联任务 (但不停止进程)
    security:
      - APIKeyHeader: []
    parameters:
      - name: task_id
        in: path
        type: integer
        required: true
    responses:
      204:
        description: 删除成功
    """
    task = Task.query.get_or_404(task_id)
    db.session.delete(task)
    db.session.commit()
    return '', 204


@task_bp.route('/api/tasks/<int:task_id>/detail', methods=['GET'])
@token_required
def get_task_detail(task_id):
    """
    获取任务具体标定与参数
    ---
    tags:
      - 任务管理 (Tasks)
    summary: 获取任务细节
    security:
      - APIKeyHeader: []
    parameters:
      - name: task_id
        in: path
        type: integer
        required: true
    responses:
      200:
        description: 带有图像的标定信息
    """
    task = Task.query.get_or_404(task_id)

    # 获取任务详情，包括标定图像
    task_data = task.to_dict()

    # 如果有标定图像，添加图像数据
    if task.algorithm_parameters and 'calibration' in task.algorithm_parameters:
        calibration = task.algorithm_parameters['calibration']
        if 'image_path' in calibration:
            # 获取图像数据
            image_data = get_calibration_image(task_id)
            if image_data:
                calibration['image_data'] = image_data

    return jsonify(task_data)


@task_bp.route('/api/tasks/<int:task_id>/preview', methods=['POST'])
@token_required
def set_task_preview(task_id):
    """打开或关闭检测预览。页面每几秒续一次，关掉窗口后边缘停止回传。"""
    from app.models import EdgeNode
    from app.services.detection_preview import object_labelmap, preview_engines, preview_hub
    from app.services.mqtt_service import mqtt_service

    task = Task.query.get_or_404(task_id)
    body = request.get_json(silent=True) or {}
    enabled = bool(body.get('enabled', True))
    view = body.get('view')
    if not isinstance(view, str) or not view.strip():
        return jsonify({'error': '缺少预览窗口标识'}), 400

    engine = None
    if not task.is_exam_pipeline() and task.algorithm_id:
        algo = Algorithm.query.get(task.algorithm_id)
        engine = algo.resolved_engine() if algo else ''
    engines = preview_engines(task, engine)
    if enabled and not engines:
        return jsonify({'error': '这个任务没有目标检测或姿态检测，不能预览'}), 400

    node = EdgeNode.query.get(task.edge_node_id) if task.edge_node_id else None
    if enabled and node is None:
        return jsonify({'error': '任务没有绑定算力节点'}), 400

    state = preview_hub.set_view(task.id, view, enabled, body.get('issued_at'))
    if state != 'ignored' and node is not None:
        live = preview_hub.is_live(task.id)
        try:
            mqtt_service.publish_task_preview(node.mac_address, {
                'task_id': task.id,
                'enabled': live,
                'labelmap': object_labelmap(task, engine) if live else {},
            })
        except Exception as exc:
            current_app.logger.warning(f'preview publish failed: {exc}')
    if state in ('on', 'off'):
        current_app.logger.info(f'Detection preview {state} task={task.id}')

    return jsonify({
        'enabled': preview_hub.is_live(task.id),
        'engines': engines,
        'task_status': task.status,
        'node_status': node.status if node else None,
    })


@task_bp.route('/api/tasks/<int:task_id>/preview', methods=['GET'])
@token_required
def get_task_preview(task_id):
    """最新一帧检测画面。没有打开预览、或边缘还没回传时 waiting 为 true。"""
    from app.services.detection_preview import preview_hub

    Task.query.get_or_404(task_id)
    resp = jsonify(preview_hub.snapshot(task_id))
    resp.headers['Cache-Control'] = 'no-store'
    return resp
