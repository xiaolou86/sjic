"""
算法目录：上架「算法」（按引擎），任务内挂「规则/场景预设」。

- type / engine：对客户可见的算法能力（通常 1:1，如 object_detection）
- scene_presets：任务里可勾选添加的规则/行为模板（手机、帽子、张望等）
摄像头 mount_position（前/后/侧/正上方）只影响姿态几何，不再使用 camera_role。
"""

ENGINES = {
    'object_detection': {
        'label': '目标检测',
        'needs_model': True,
        'description': '识别手机、帽子、转头、翻书、传递纸条、眼镜、手表、火情、烟雾、人员倒地等',
    },
    'pose_behavior': {
        'label': '姿态行为检测',
        'needs_model': True,
        'description': '张望、低头、捂嘴、巡场、考台旁站人、滞留、聚集等',
    },
    'camera_health': {
        'label': '摄像头遮挡',
        'needs_model': False,
        'description': '无模型：外圈画面被挡住或整幅发平',
        'hidden': True,
    },
    'mouse_idle': {
        'label': '鼠标空闲检测',
        'needs_model': False,
        'description': '无视觉模型：依赖边缘鼠标活动时间戳（有鼠标考场）',
    },
    'belt_broken': {
        'label': '皮带破损检测',
        'needs_model': True,
        'description': '工业：皮带表面故障',
        'hidden': True,
    },
    'belt_deviation_detection': {
        'label': '皮带跑偏检测',
        'needs_model': True,
        'description': '工业：皮带跑偏',
        'hidden': True,
    },
    'belt_broken_series': {
        'label': '皮带撕裂序列检测',
        'needs_model': True,
        'description': '工业：连续撕裂',
        'hidden': True,
    },
    'belt_broken_high': {
        'label': '高精度皮带撕裂检测',
        'needs_model': True,
        'description': '工业：高精度表面撕裂',
        'hidden': True,
    },
}

CATEGORIES = [
    {'value': 'exam', 'label': '驾考监考'},
    {'value': 'industrial', 'label': '工业检测'},
    {'value': 'generic', 'label': '通用'},
]

CAMERA_MOUNT_POSITIONS = [
    {'value': 'front_top', 'label': '前上方', 'hint': '考生前方高处，能看到脸'},
    {'value': 'back_top', 'label': '后上方', 'hint': '考生后方高处，主要看到后脑/后背'},
    {'value': 'side_top', 'label': '侧上方', 'hint': '侧面高处，以侧脸为主'},
    {'value': 'top', 'label': '正上方', 'hint': '接近天花板垂直向下'},
]

# 目标检测任务内可添加的场景/规则预设。类别在创建任务时按模型 labelmap 选择。
# 人员滞留/聚集不在这里：目标检测已没有人这个类别，改由姿态按检出人数统计。
OD_SCENE_PRESETS = [
    {
        'id': 'phone_detect',
        'model_labels': ['phone'],
        'type': 'presence',
        'name': '识别手机',
        'description': '出现手机即告警（需模型含 phone 类）',
        'defaults': {
            'alert_type': 'phone_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'using_phone',
        'model_labels': ['using_phone'],
        'type': 'presence',
        'name': '使用手机',
        'description': '检测到使用手机时告警',
        'defaults': {
            'alert_type': 'using_phone',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'bend',
        'model_labels': ['bend'],
        'type': 'presence',
        'name': '弯腰',
        'description': '检测到弯腰时告警',
        'defaults': {
            'alert_type': 'bend',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'book',
        'model_labels': ['book'],
        'type': 'presence',
        'name': '书',
        'description': '检测到书时告警',
        'defaults': {
            'alert_type': 'book',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'bow_head',
        'model_labels': ['bow_head'],
        'type': 'presence',
        'name': '低头',
        'description': '检测到低头时告警',
        'defaults': {
            'alert_type': 'bow_head',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'hand-raising',
        'model_labels': ['hand-raising'],
        'type': 'presence',
        'name': '举手',
        'description': '检测到举手时告警',
        'defaults': {
            'alert_type': 'hand-raising',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'raise_head',
        'model_labels': ['raise_head'],
        'type': 'presence',
        'name': '抬头',
        'description': '检测到抬头时告警',
        'defaults': {
            'alert_type': 'raise_head',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'reading',
        'model_labels': ['reading'],
        'type': 'presence',
        'name': '阅读',
        'description': '检测到阅读时告警',
        'defaults': {
            'alert_type': 'reading',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'sleep',
        'model_labels': ['sleep'],
        'type': 'presence',
        'name': '睡觉',
        'description': '检测到睡觉时告警',
        'defaults': {
            'alert_type': 'sleep',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'turn_head',
        'model_labels': ['turn_head'],
        'type': 'presence',
        'name': '转头',
        'description': '检测到转头时告警',
        'defaults': {
            'alert_type': 'turn_head',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'upright',
        'model_labels': ['upright'],
        'type': 'presence',
        'name': '坐姿端正',
        'description': '检测到坐姿端正时告警',
        'defaults': {
            'alert_type': 'upright',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'writing',
        'model_labels': ['writing'],
        'type': 'presence',
        'name': '书写',
        'description': '检测到书写时告警',
        'defaults': {
            'alert_type': 'writing',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'hat_detect',
        'model_labels': ['hat'],
        'type': 'presence',
        'name': '识别戴帽',
        'description': '出现帽子即告警（需模型含 hat 类）',
        'defaults': {
            'alert_type': 'hat_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'nohat_detect',
        'model_labels': ['nohat'],
        'type': 'presence',
        'name': '识别未戴帽',
        'description': '检测到未戴帽时告警',
        'defaults': {
            'alert_type': 'nohat_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'booknotes',
        'model_labels': ['booknotes'],
        'type': 'presence',
        'name': '识别翻书',
        'description': '检测到翻书行为时告警',
        'defaults': {
            'alert_type': 'booknotes',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'turnhead',
        'model_labels': ['turnhead'],
        'type': 'presence',
        'name': '转头',
        'description': '检测到转头时告警',
        'defaults': {
            'alert_type': 'turnhead',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'passnotes',
        'model_labels': ['passnotes'],
        'type': 'presence',
        'name': '识别传递纸条',
        'description': '检测到传递纸条行为时告警',
        'defaults': {
            'alert_type': 'passnotes',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'glasses_detect',
        'model_labels': ['glasses'],
        'type': 'presence',
        'name': '识别眼镜',
        'description': '出现眼镜即告警。拍摄题目请用混合任务里的融合场景',
        'defaults': {
            'alert_type': 'glasses_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'watch_detect',
        'model_labels': ['watch'],
        'type': 'presence',
        'name': '识别手表',
        'description': '出现手表即告警。点击手表请用混合任务里的融合场景',
        'defaults': {
            'alert_type': 'watch_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'fire_detect',
        'model_labels': ['fire'],
        'type': 'presence',
        'name': '识别火情',
        'description': '出现火焰即告警',
        'defaults': {
            'alert_type': 'fire_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'smoke_detect',
        'model_labels': ['smoking', 'smooking', 'smoke'],
        'type': 'presence',
        'name': '识别烟雾',
        'description': '出现烟雾即告警',
        'defaults': {
            'alert_type': 'smoke_detect',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'person_fall',
        'model_labels': ['fall', 'person_fall'],
        'type': 'presence',
        'name': '人员倒地',
        'description': '人员倒地',
        'defaults': {
            'alert_type': 'person_fall',
            'class_ids': [],
            'enabled': True,
        },
    },
    {
        'id': 'camera_occlusion',
        'type': 'camera_occlusion',
        'name': '摄像头遮挡',
        'description': '外圈画面被挡住或整幅发平。用目标检测已经解码的画面判断，不另拉视频',
        'defaults': {
            'alert_type': 'camera_blocked',
            'cover_ratio': 0.25,
            'seconds': 3,
            'schedule_start': '08:00',
            'schedule_end': '18:00',
            'class_ids': [],
            'enabled': True,
        },
    },
]

POSE_SCENE_PRESETS = [
    {
        'id': 'not_looking_screen',
        'type': 'gaze_away',
        'name': '东张西望',
        'description': '只报非站立。考台旁站人那套成立时不报；人框高宽比达标且脚在身体下方时也不报。坐着把腿伸向前方仍会报。后上方和侧上方鼻、双眼、双耳五个点置信度都至少 0.5 算转头；前上方和正上方是明显抬头或左右张望，低头看屏幕不算',
        'defaults': {
            'seconds': 15,
            'yaw_degrees': 25,
            'alert_type': 'gaze_away',
            'enabled': True,
        },
    },
    {
        'id': 'head_down',
        'type': 'head_down',
        'name': '长时间低头',
        'description': '长时间低头',
        'defaults': {
            'seconds': 15,
            'pitch_degrees': 30,
            'alert_type': 'head_down',
            'enabled': True,
        },
    },
    {
        'id': 'finger_screen',
        'type': 'finger_point',
        'name': '手指屏幕',
        'description': '只报站立。非站立不报，是否站立与考台旁站人同一套判断。沿躯干前下方伸臂指向屏幕。相对开始时的位置走远了就重新计时，路过摆臂不算',
        'defaults': {
            'seconds': 2,
            'require_standing': True,
            'min_reach_ratio': 0.45,
            'elbow_min_degrees': 100,
            'elbow_max_degrees': 130,
            'max_move_ratio': 1.0,
            'alert_type': 'finger_screen',
            'enabled': True,
        },
    },
    {
        'id': 'cover_mouth',
        'type': 'cover_mouth',
        'name': '捂嘴报题',
        'description': '参照鼻子和眼睛。没有鼻子，或两只眼睛都没有，直接丢弃。任一手腕到鼻子小于 3 倍鼻眼距，作为第一波筛选',
        'defaults': {
            'seconds': 3,
            'alert_type': 'cover_mouth',
            'enabled': True,
        },
    },
    {
        'id': 'desk_stand',
        'type': 'desk_stand',
        'name': '考台旁站人',
        'description': '没有骨骼点则跳过。人框高宽比达标后，至少一条腿的膝角伸直，且肩-髋与髋-膝的上下身夹角也伸直，并几乎不动达到设定时长，记为辅助作弊',
        'defaults': {
            'seconds': 10,
            'min_height_width': 1.6,
            'min_knee_degrees': 150,
            'min_hip_degrees': 140,
            'max_move_ratio': 1.0,
            'alert_type': 'desk_stand',
            'enabled': True,
        },
    },
    {
        'id': 'invigilator_absent',
        'type': 'invigilator_absent',
        'name': '考试员不巡场',
        'description': '考场需 2 名考官站立巡场；站立人数持续少于阈值则告警（默认每 2 分钟判定）',
        'defaults': {
            'seconds': 120,
            'min_standing': 2,
            'alert_type': 'invigilator_absent',
            'enabled': True,
        },
    },
    {
        'id': 'person_linger',
        'type': 'linger',
        'name': '人员滞留',
        'description': '区域内持续有人',
        'defaults': {
            'linger_seconds': 300,
            'alert_type': 'exam_area_linger',
            'enabled': True,
        },
    },
    {
        'id': 'aisle_crowd',
        'type': 'crowd_count',
        'name': '通道人员聚集',
        'description': '区域内人数持续超限',
        'defaults': {
            'min_count': 5,
            'seconds': 10,
            'alert_type': 'aisle_crowd',
            'enabled': True,
        },
    },
]


# 同一帧需要目标检测框 + 姿态关键点的场景。只在混合任务里可选。
FUSION_SCENE_PRESETS = [
    {
        'id': 'smart_glasses',
        'type': 'smart_glasses',
        'name': 'AI智能眼镜拍摄题目',
        'description': '先检出眼镜，再统计戴镜人员手指触碰镜脚（耳朵附近）的次数',
        'requires': ['object_detection', 'pose_behavior'],
        'defaults': {
            'seconds': 30,
            'min_touches': 3,
            'ear_dist_ratio': 0.28,
            'class_ids': [],
            'alert_type': 'smart_glasses',
            'enabled': True,
        },
    },
    {
        'id': 'smart_watch',
        'type': 'smart_watch',
        'name': '智能手表作弊检测',
        'description': '先检出手表，再看另一只手是否点击这块表。点击 1 次即有作弊嫌疑',
        'requires': ['object_detection', 'pose_behavior'],
        'defaults': {
            'seconds': 30,
            'min_touches': 1,
            'watch_dist_ratio': 0.50,
            'class_ids': [],
            'alert_type': 'smart_watch',
            'enabled': True,
        },
    },
]


def detection_scene_count():
    """运行概览「算法场景」：目标检测场景与姿态检测场景之和。"""
    return len(OD_SCENE_PRESETS) + len(POSE_SCENE_PRESETS)


def _od_schema():
    return {
        'scene_presets': OD_SCENE_PRESETS,
        'ui': {'editor': 'detection_rules'},
        'default_task_params': {'rules': []},
    }


def _pose_schema():
    return {
        'scene_presets': POSE_SCENE_PRESETS,
        'ui': {'editor': 'pose_behavior'},
        'default_task_params': {'behaviors': []},
    }


# 上架的「算法」= 引擎级能力（客户建任务时选这个，再往里加多条规则/场景）
PRODUCT_ALGORITHMS = [
    {
        'type': 'object_detection',
        'engine': 'object_detection',
        'name': '目标检测',
        'description': '手机、帽子、转头、翻书、传递纸条、眼镜、手表、火情、烟雾、人员倒地等',
        'category': 'exam',
        'parameter_schema': _od_schema(),
    },
    {
        'type': 'pose_behavior',
        'engine': 'pose_behavior',
        'name': '姿态行为检测',
        'description': '不看屏幕、张望、捂嘴报题、巡场、考台旁站人、滞留、聚集等',
        'category': 'exam',
        'parameter_schema': _pose_schema(),
    },
    {
        'type': 'camera_health',
        'engine': 'camera_health',
        'name': '摄像头遮挡',
        'description': '外圈格子失去纹理即告警，不区分全黑和局部遮挡',
        'category': 'exam',
        'hidden': True,
        'parameter_schema': {
            'ui': {'editor': 'camera_health'},
            'default_schedule': {
                'schedule_start': '08:00',
                'schedule_end': '18:00',
            },
            'default_task_params': {
                'cover_ratio': 0.25,
                'seconds': 3,
                'alert_type': 'camera_blocked',
            },
        },
    },
    {
        'type': 'mouse_idle',
        'engine': 'mouse_idle',
        'name': '鼠标空闲检测',
        'description': '超过设定时长无鼠标操作（有鼠标考场）',
        'category': 'exam',
        'parameter_schema': {
            'ui': {'editor': 'mouse_idle'},
            'default_task_params': {
                'idle_seconds': 60,
                'alert_type': 'mouse_idle',
            },
        },
    },
    {
        'type': 'belt_broken',
        'engine': 'belt_broken',
        'name': '皮带表面故障检测',
        'description': '检测皮带表面破损划伤',
        'category': 'industrial',
        'hidden': True,
        'parameter_schema': {'ui': {'editor': 'belt'}},
    },
    {
        'type': 'belt_deviation_detection',
        'engine': 'belt_deviation_detection',
        'name': '皮带跑偏检测',
        'description': '基于边缘检测和截面分析的皮带跑偏监测',
        'category': 'industrial',
        'hidden': True,
        'parameter_schema': {'ui': {'editor': 'belt_deviation'}},
    },
    {
        'type': 'belt_broken_series',
        'engine': 'belt_broken_series',
        'name': '皮带撕裂与磨损检测',
        'description': '皮带连续撕裂检测',
        'category': 'industrial',
        'hidden': True,
        'parameter_schema': {'ui': {'editor': 'belt'}},
    },
    {
        'type': 'belt_broken_high',
        'engine': 'belt_broken_high',
        'name': '高精度皮带表面撕裂检测',
        'description': '高精度皮带表面撕裂检测',
        'category': 'industrial',
        'hidden': True,
        'parameter_schema': {'ui': {'editor': 'belt'}},
    },
]

def is_hidden_algorithm(engine=None, algorithm_type=None, category=None) -> bool:
    """矿场皮带类算法先从清单和任务选择里隐藏，实现仍保留。"""
    if category == 'industrial':
        return True
    for key in (engine, algorithm_type):
        meta = ENGINES.get((key or '').strip())
        if meta and meta.get('hidden'):
            return True
    return False


def engine_needs_model(engine: str) -> bool:
    meta = ENGINES.get(engine) or {}
    return bool(meta.get('needs_model', True))


def get_product(product_type: str):
    for item in PRODUCT_ALGORITHMS:
        if item['type'] == product_type:
            return item
    return None


def get_product_by_engine(engine: str):
    engine = (engine or '').strip()
    for item in PRODUCT_ALGORITHMS:
        if item.get('engine') == engine or item.get('type') == engine:
            return item
    return None


def schema_for_engine(engine: str) -> dict:
    """按引擎取完整 parameter_schema（含 scene_presets）。"""
    product = get_product_by_engine(engine)
    if not product:
        return {}
    return dict(product.get('parameter_schema') or {})


def _merge_scene_presets(existing, catalog):
    """按当前目录输出场景。目录里已经去掉的预设不再留在模板和上架算法上。"""
    existing = list(existing or [])
    catalog = list(catalog or [])
    if not catalog:
        return existing
    by_id = {p.get('id'): dict(p) for p in existing if p.get('id')}
    ordered = []
    for p in catalog:
        pid = p.get('id')
        if not pid:
            continue
        if pid in by_id:
            # 保留实例侧已改字段，但补齐缺失的 defaults/description
            cur = by_id[pid]
            merged = dict(p)
            merged.update(cur)
            if isinstance(p.get('defaults'), dict):
                merged['defaults'] = {**(p.get('defaults') or {}), **(cur.get('defaults') or {})}
                # 旧目录把检测场景预填成 class 0；任务里改为必选，不再保留这个占位。
                if (p.get('defaults') or {}).get('class_ids') == [] and merged['defaults'].get('class_ids') == [0]:
                    merged['defaults']['class_ids'] = []
            ordered.append(merged)
        else:
            ordered.append(dict(p))
    return ordered


def merge_catalog_schema(existing_schema, engine: str, *, origin=None) -> dict:
    """用目录补齐/合并 scene_presets / ui / default_task_params，保留 publish_meta 等。"""
    base = schema_for_engine(engine)
    schema = dict(existing_schema or {})
    if base.get('scene_presets'):
        merged_presets = _merge_scene_presets(
            schema.get('scene_presets'), base['scene_presets']
        )
        schema['scene_presets'] = merged_presets
    if not schema.get('ui') and base.get('ui'):
        schema['ui'] = base['ui']
    if 'default_task_params' not in schema and 'default_task_params' in base:
        schema['default_task_params'] = base['default_task_params']
    if origin and not schema.get('origin'):
        schema['origin'] = origin
    return schema


def catalog_for_api():
    visible_products = [p for p in PRODUCT_ALGORITHMS if not p.get('hidden')]
    visible_categories = {p.get('category') for p in visible_products}
    return {
        'engines': [
            {'value': k, **v}
            for k, v in ENGINES.items()
            if not v.get('hidden')
        ],
        'categories': [c for c in CATEGORIES if c['value'] in visible_categories or c['value'] == 'generic'],
        'products': [
            {
                'type': p['type'],
                'engine': p['engine'],
                'name': p['name'],
                'description': p['description'],
                'category': p['category'],
                'parameter_schema': p.get('parameter_schema') or {},
                'needs_model': engine_needs_model(p.get('engine') or p['type']),
            }
            for p in visible_products
        ],
        'od_scene_presets': OD_SCENE_PRESETS,
        'pose_scene_presets': POSE_SCENE_PRESETS,
        'fusion_scene_presets': FUSION_SCENE_PRESETS,
        'camera_mount_positions': CAMERA_MOUNT_POSITIONS,
        'alert_type_labels': alert_type_labels(),
    }


def alert_type_labels():
    """alert_type → 客户可读场景名（概览/告警列表用）。"""
    labels = {}
    for preset in OD_SCENE_PRESETS + POSE_SCENE_PRESETS + FUSION_SCENE_PRESETS:
        at = (preset.get('defaults') or {}).get('alert_type')
        if at and preset.get('name'):
            labels[at] = preset['name']
    for product in PRODUCT_ALGORITHMS:
        defaults = (product.get('parameter_schema') or {}).get('default_task_params') or {}
        at = defaults.get('alert_type')
        if at and product.get('name'):
            labels.setdefault(at, product['name'])
        engine = product.get('engine') or product.get('type')
        if engine and product.get('name'):
            labels.setdefault(engine, product['name'])
    for engine, meta in ENGINES.items():
        labels.setdefault(engine, meta.get('label') or engine)
    return labels


def label_for_alert_type(alert_type: str) -> str:
    if not alert_type:
        return '未知场景'
    return alert_type_labels().get(alert_type, alert_type)
