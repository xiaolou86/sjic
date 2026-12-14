import React, { useState, useEffect } from 'react';
import {
  Grid, Paper, Table, TableBody, TableCell, TableContainer, TableHead,
  TableRow, Button, Dialog, DialogTitle, DialogContent, DialogActions,
  TextField, Select, MenuItem, IconButton, FormControl,
  Typography, Divider, Box, InputAdornment, Alert, Chip
} from '@mui/material';
import { Add, Edit, Delete, PlayArrow, Stop, Info, Search } from '@mui/icons-material';
import axios from '../utils/axios';
import { isTaskActive, taskStatusLabel } from '../utils/taskStatus';
import BeltCalibrationTool from '../components/BeltCalibrationTool';
import BeltDeviationCalibrationTool from '../components/BeltDeviationCalibrationTool';
import DetectionRulesEditor from '../components/DetectionRulesEditor';
import PoseBehaviorEditor from '../components/PoseBehaviorEditor';
import FusionScenesEditor from '../components/FusionScenesEditor';
import DetectionPreviewDialog, { taskPreviewEngines } from '../components/DetectionPreviewDialog';
import ScrollableDataPage, { scrollTableContainerSx } from '../components/ScrollableDataPage';

const CAMERA_OCCLUSION_SCHEDULE = { schedule_start: '08:00', schedule_end: '18:00' };

function cameraOcclusionSchedule(catalog) {
  const product = (catalog?.products || []).find(
    (item) => (item.engine || item.type) === 'camera_health',
  );
  const sched = product?.parameter_schema?.default_schedule || {};
  return {
    schedule_start: sched.schedule_start || CAMERA_OCCLUSION_SCHEDULE.schedule_start,
    schedule_end: sched.schedule_end || CAMERA_OCCLUSION_SCHEDULE.schedule_end,
  };
}

function mergeAlgoDefaults(algorithm, prevParams = {}) {
  const defaults = algorithm?.parameter_schema?.default_task_params || {};
  const next = { ...defaults, ...prevParams };
  // 按引擎建任务：默认空规则列表，由用户添加多个场景
  if (!Array.isArray(prevParams.rules)) {
    next.rules = Array.isArray(defaults.rules) ? [...defaults.rules] : [];
  }
  if (!Array.isArray(prevParams.behaviors)) {
    next.behaviors = Array.isArray(defaults.behaviors) ? [...defaults.behaviors] : [];
  }
  if (algorithm?.labels?.length && (!next.labels || next.labels.length === 0)) {
    next.labels = algorithm.labels;
  }
  return next;
}

function sceneMissingClass(item) {
  if (!item || item.enabled === false) return false;
  if (item.type === 'camera_occlusion' || item.scene_preset_id === 'camera_occlusion') return false;
  return !Array.isArray(item.class_ids) || item.class_ids.length === 0;
}

function detectionClassError(params) {
  const rules = Array.isArray(params?.rules) ? params.rules : [];
  const fusions = Array.isArray(params?.fusions) ? params.fusions : [];
  const missing = rules.find(sceneMissingClass) || fusions.find(sceneMissingClass);
  if (!missing) return '';
  return `检测场景「${missing.name || '未命名'}」需要选择类别`;
}

function taskFieldErrors(formData) {
  return {
    name: !String(formData.name || '').trim(),
    node: !formData.edge_node_id,
    camera: !formData.cameraId,
    algorithm: formData.pipeline === 'exam'
      ? (!formData.od_algorithm_id && !formData.pose_algorithm_id)
      : !formData.algorithm_id,
    classMessage: detectionClassError(formData.algorithm_parameters),
  };
}

function hasTaskFieldErrors(errors) {
  return errors.name || errors.node || errors.camera || errors.algorithm || Boolean(errors.classMessage);
}

function cameraShareWarning(tasks, formData, editingTask) {
  if (formData?.pipeline !== 'exam' || !formData.cameraId) return '';
  const others = (tasks || []).filter((task) => (
    task.cameraId === formData.cameraId && task.id !== editingTask?.id
  ));
  const hit = others.filter((task) => (
    task.od_algorithm_id
    || task.pose_algorithm_id
    || task.algorithm_engine === 'object_detection'
    || task.algorithm_engine === 'pose_behavior'
  ));
  if (!hit.length) return '';
  return `该摄像头已有任务「${hit.map((task) => task.name).join('、')}」在使用目标检测或姿态，同时运行会各拉一路视频`;
}

function taskAlgorithmLabel(task, algorithms) {
  if (task?.pipeline === 'exam' || task?.od_algorithm_id || task?.pose_algorithm_id) {
    const names = [];
    if (task.od_algorithm_id) {
      names.push(algorithms.find((item) => item.id === task.od_algorithm_id)?.name || '目标检测');
    }
    if (task.pose_algorithm_id) {
      names.push(algorithms.find((item) => item.id === task.pose_algorithm_id)?.name || '姿态行为检测');
    }
    return names.join(' + ') || '混合';
  }
  return algorithms.find((item) => item.id === task?.algorithm_id)?.name || '';
}

function getTaskSceneNames(task) {
  const params = task?.algorithm_parameters || {};
  const items = [
    ...(Array.isArray(params.rules) ? params.rules : []),
    ...(Array.isArray(params.behaviors) ? params.behaviors : []),
    ...(Array.isArray(params.fusions) ? params.fusions : []),
  ];
  return items
    .filter((item) => item && item.enabled !== false)
    .map((item) => item.name || '')
    .filter(Boolean);
}

function Tasks() {
  const isSuperAdmin = localStorage.getItem('user_role') === 'vendor';
  const [tasks, setTasks] = useState([]);
  const [cameras, setCameras] = useState([]);
  const [algorithms, setAlgorithms] = useState([]);
  const [nodes, setNodes] = useState([]);
  const [catalog, setCatalog] = useState(null);
  const [openDialog, setOpenDialog] = useState(false);
  const [editingTask, setEditingTask] = useState(null);
  const [formData, setFormData] = useState({
    name: '',
    cameraId: '',
    edge_node_id: '',
    confidence: 0.5,
    pipeline: 'single',
    algorithm_id: '',
    od_algorithm_id: '',
    pose_algorithm_id: '',
    schedule_start: '',
    schedule_end: '',
    algorithm_parameters: {
      labels: [],
      min_area_cm2: 100,
      calibration: {
        belt_width: 0,
        points: []
      },
      regions: []
    }
  });
  const [openDetailDialog, setOpenDetailDialog] = useState(false);
  const [previewTask, setPreviewTask] = useState(null);
  const [selectedTask, setSelectedTask] = useState(null);
  const [formError, setFormError] = useState('');
  const [submitAttempted, setSubmitAttempted] = useState(false);

  // Filtering States
  const [filterNodeId, setFilterNodeId] = useState('all');
  const [filterStatus, setFilterStatus] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');

  const taskAlgorithms = algorithms.filter((a) => a.published === true);
  const selectedAlgorithm = algorithms.find((a) => a.id === formData.algorithm_id);
  const odAlgorithms = taskAlgorithms.filter((a) => (a.engine || a.type) === 'object_detection');
  const poseAlgorithms = taskAlgorithms.filter((a) => (a.engine || a.type) === 'pose_behavior');
  const isExamPipeline = formData.pipeline === 'exam';

  const extractApiError = (error, fallback) => {
    const data = error?.response?.data;
    if (typeof data?.error === 'string' && data.error) return data.error;
    if (typeof data?.message === 'string' && data.message) return data.message;
    return fallback;
  };

  useEffect(() => {
    fetchMetadata();
    fetchTasks();
    // 5秒轮询一次，仅更新任务状态，减少不必要的元数据请求
    const timer = setInterval(() => {
      fetchTasks();
    }, 5000);
    return () => clearInterval(timer);
  }, []);

  // 当选择了节点且未显式选择视频源时，自动回填节点绑定的视频源（最佳实践：降低重复配置）
  useEffect(() => {
    if (!formData.edge_node_id) return;
    if (formData.cameraId) return;
    const node = nodes.find(n => String(n.id) === String(formData.edge_node_id));
    const ids = Array.isArray(node?.bound_camera_ids) ? node.bound_camera_ids : [];
    // 仅当节点只绑定了 1 个视频源时才自动回填；否则改为提示 + 过滤列表，避免误选
    if (ids.length === 1) {
      setFormData(prev => ({ ...prev, cameraId: ids[0] }));
    }
  }, [formData.edge_node_id, formData.cameraId, nodes]);

  const getNodeBoundCameraIds = () => {
    if (!formData.edge_node_id) return null;
    const node = nodes.find(n => String(n.id) === String(formData.edge_node_id));
    const ids = Array.isArray(node?.bound_camera_ids) ? node.bound_camera_ids : [];
    return ids;
  };

  const fetchMetadata = async () => {
    try {
      const [camerasRes, algorithmsRes, nodesRes, catalogRes] = await Promise.all([
        axios.get('/api/cameras'),
        axios.get('/api/algorithms'),
        axios.get('/api/nodes'),
        axios.get('/api/algorithms/catalog').catch(() => null),
      ]);
      setCameras(camerasRes || []);
      setAlgorithms(algorithmsRes || []);
      setNodes(nodesRes || []);
      setCatalog(catalogRes);
    } catch (error) {
      console.error('Error fetching metadata:', error);
    }
  };

  const fetchTasks = async () => {
    try {
      const tasksRes = await axios.get('/api/tasks');
      setTasks(tasksRes || []);
    } catch (error) {
      console.error('Error fetching tasks:', error);
    }
  };

  const buildTaskPayload = (source) => {
    const payload = {
      ...source,
      algorithm_parameters: { ...(source.algorithm_parameters || {}) },
    };
    delete payload.pipeline;
    delete payload.id;
    if (source.pipeline === 'exam') {
      payload.algorithm_id = null;
      payload.od_algorithm_id = source.od_algorithm_id || null;
      payload.pose_algorithm_id = source.pose_algorithm_id || null;
    } else {
      payload.od_algorithm_id = null;
      payload.pose_algorithm_id = null;
    }
    return payload;
  };

  const rejectIfIncomplete = () => {
    setSubmitAttempted(true);
    const errors = taskFieldErrors(formData);
    if (hasTaskFieldErrors(errors)) {
      setFormError('请补全标红的必填项');
      return true;
    }
    setFormError('');
    return false;
  };

  const handleCreate = async () => {
    if (rejectIfIncomplete()) return;
    try {
      const response = await axios.post('/api/tasks', buildTaskPayload(formData));
      setTasks([...tasks, response]);
      setOpenDialog(false);
      resetForm();
      fetchTasks();
    } catch (error) {
      console.error('Error creating task:', error);
      setFormError(extractApiError(error, '创建任务失败'));
    }
  };

  const handleUpdate = async () => {
    if (rejectIfIncomplete()) return;
    try {
      await axios.put(`/api/tasks/${editingTask.id}`, buildTaskPayload(formData));
      setOpenDialog(false);
      resetForm();
      fetchTasks();
    } catch (error) {
      console.error('Error updating task:', error);
      setFormError(extractApiError(error, '更新任务失败'));
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm('确定要删除该任务吗？此操作不可恢复。')) return;
    try {
      await axios.delete(`/api/tasks/${id}`);
      fetchTasks();
    } catch (error) {
      console.error('Error deleting task:', error);
    }
  };

  const handleEdit = (task) => {
    setFormError('');
    setSubmitAttempted(false);
    setFormData({
      id: task.id,
      name: task.name,
      cameraId: task.cameraId,
      pipeline: (task.pipeline === 'exam' || task.od_algorithm_id || task.pose_algorithm_id) ? 'exam' : 'single',
      algorithm_id: task.algorithm_id || '',
      od_algorithm_id: task.od_algorithm_id || '',
      pose_algorithm_id: task.pose_algorithm_id || '',
      edge_node_id: task.edge_node_id || '',
      confidence: task.confidence,
      alertThreshold: task.alertThreshold,
      schedule_start: task.schedule_start || '',
      schedule_end: task.schedule_end || '',
      algorithm_parameters: task.algorithm_parameters || {}
    });

    setEditingTask(task);
    setOpenDialog(true);
  };

  const resetForm = () => {
    setEditingTask(null);
    setFormError('');
    setSubmitAttempted(false);
    setFormData({
      name: '',
      cameraId: '',
      edge_node_id: (filterNodeId !== 'all' && filterNodeId !== 'unassigned') ? filterNodeId : '',
      confidence: 0.5,
      alertThreshold: 3,
      pipeline: 'single',
      algorithm_id: '',
      od_algorithm_id: '',
      pose_algorithm_id: '',
      schedule_start: '',
      schedule_end: '',
      algorithm_parameters: {
        labels: [],
        min_area_cm2: 100,
        calibration: {
          belt_width: 0,
          points: []
        },
        regions: [],
        rules: [],
        behaviors: [],
        fusions: []
      }
    });
  };

  const handleStartDetection = async (task) => {
    try {
      await axios.post('/api/detection/start', {
        task_id: task.id
      });
      fetchTasks();
    } catch (error) {
      console.error('Error starting detection:', error);
    }
  };

  const handleStopDetection = async (task) => {
    try {
      await axios.post('/api/detection/stop', {
        task_id: task.id
      });
      task.status = 'stopped';
      fetchTasks();
    } catch (error) {
      console.error('Error stopping detection:', error);
    }
  };

  const handleCalibrate = (calibrationData) => {
    setFormData(prev => ({
      ...prev,
      algorithm_parameters: {
        ...prev.algorithm_parameters,
        calibration: calibrationData.calibration
      }
    }));
  };

  // 根据算法类型返回对应的标定工具
  const renderCalibrationTool = () => {
    if (!formData.algorithm_id) return null;

    const algorithm = algorithms.find(a => a.id === formData.algorithm_id);
    if (!algorithm) return null;

    console.log('algorithm.type=', algorithm.type, 'engine=', algorithm.engine)
    const engine = algorithm.engine || algorithm.type;
    switch (engine) {
      case 'belt_broken':
        return (
          <BeltCalibrationTool
            cameraId={formData.cameraId}
            onCalibrate={handleCalibrate}
          />
        );
      case 'belt_deviation_detection':
        return (
          <BeltDeviationCalibrationTool
            cameraId={formData.cameraId}
            algorithm_parameters={formData.algorithm_parameters}
            onCalibrate={handleCalibrate}
          />
        );
      default:
        return null;
    }
  };

  // 处理查看详情
  const handleViewDetail = async (task) => {
    try {
      // 获取任务详情，包括标定图像
      const response = await axios.get(`/api/tasks/${task.id}/detail`);
      setSelectedTask(response);
      setOpenDetailDialog(true);
    } catch (error) {
      console.error('Error fetching task detail:', error);
    }
  };

  const renderAlgorithmParams = (task) => {
    if (task.pipeline === 'exam' || task.od_algorithm_id || task.pose_algorithm_id) {
      const scenes = getTaskSceneNames(task);
      return (
        <Typography variant="body2">
          {scenes.length ? scenes.join('、') : '尚未添加场景'}
        </Typography>
      );
    }
    const algorithm = algorithms.find(a => a.id === task.algorithm_id);
    if (!algorithm) return null;

    const selectedLabels = task.algorithm_parameters?.labels || [];
    
    const labelsUI = selectedLabels.length > 0 ? (
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid item xs={12}>
          <Typography variant="subtitle2" gutterBottom>关注的检测目标：</Typography>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {selectedLabels.map(l => (
              <Chip key={String(l)} label={String(l)} variant="outlined" size="small" color="primary" />
            ))}
          </Box>
        </Grid>
      </Grid>
    ) : null;

    const specificContent = (() => {
      const engine = algorithm.engine || algorithm.type;
      switch (engine) {
        case 'object_detection': {
          const rules = Array.isArray(task.algorithm_parameters?.rules) ? task.algorithm_parameters.rules : [];
          const legacyRegion = task.algorithm_parameters?.detection_region;
          return (
            <>
              <Typography variant="subtitle2" gutterBottom>目标检测规则：</Typography>
              {rules.length === 0 && !legacyRegion && (
                <Typography color="text.secondary">未配置规则</Typography>
              )}
              {rules.map((rule, idx) => (
                <Box key={rule.id || idx} sx={{ mb: 2 }}>
                  <Typography>
                    {rule.name || ''}
                    {rule.enabled === false ? '（已关闭）' : ''}
                    {rule.type === 'camera_occlusion' ? ` · 外圈 ${rule.cover_ratio ?? 0.25} · 持续 ${rule.seconds ?? 3} 秒` : ''}
                    {rule.type === 'linger' ? ` · 驻留 ${rule.linger_seconds ?? 5} 秒` : ''}
                    {rule.type === 'crowd_count' ? ` · ≥${rule.min_count ?? 5}人 / ${rule.seconds ?? 10}秒` : ''}
                    {rule.type !== 'camera_occlusion' && rule.confidence != null && rule.confidence !== '' ? ` · 置信度 ${rule.confidence}` : ''}
                    {rule.type !== 'camera_occlusion' && Array.isArray(rule.class_ids) && rule.class_ids.length ? ` · 类别 ${rule.class_ids.join(',')}` : ''}
                    {rule.type === 'camera_occlusion' ? '' : (rule.detection_region?.points?.length ? ` · ROI ${rule.detection_region.points.length} 点` : ' · 整帧')}
                    {rule.schedule_start && rule.schedule_end ? ` · 时段 ${rule.schedule_start}–${rule.schedule_end}` : ''}
                  </Typography>
                </Box>
              ))}
              {legacyRegion && rules.length === 0 && (
                <Typography>旧版检测区域：{legacyRegion.points?.length || 0} 个顶点</Typography>
              )}
            </>
          );
        }
        case 'pose_behavior': {
          const behaviors = Array.isArray(task.algorithm_parameters?.behaviors) ? task.algorithm_parameters.behaviors : [];
          return (
            <>
              <Typography variant="subtitle2" gutterBottom>姿态行为：</Typography>
              {behaviors.map((b, idx) => (
                <Typography key={b.id || idx}>
                  {b.name || ''}
                  {b.type === 'linger' ? ` · 滞留 ${b.linger_seconds ?? 300} 秒` : ''}
                  {b.type === 'crowd_count' ? ` · ≥${b.min_count ?? 5}人 / ${b.seconds ?? 10}秒` : ''}
                  {b.type !== 'linger' && b.type !== 'crowd_count' ? ` · ${b.seconds ?? '-'} 秒` : ''}
                  {b.type === 'smart_glasses' ? ` · ≥${b.min_touches ?? 3}次触碰 · 耳距 ${b.ear_dist_ratio ?? 0.28}` : ''}
                  {b.confidence != null && b.confidence !== '' ? ` · 置信度 ${b.confidence}` : ''}
                  {b.type === 'invigilator_absent' ? ` · 站立≥${b.min_standing ?? 2}` : ''}
                  {b.type === 'desk_stand' ? ` · 长高比≥${b.min_height_width ?? 1.6} · 膝角≥${b.min_knee_degrees ?? 150}° · 上下身≥${b.min_hip_degrees ?? 140}° · 静止≤${b.max_move_ratio ?? 1}倍框宽` : ''}
                  {b.detection_region?.points?.length ? ` · ROI ${b.detection_region.points.length} 点` : ''}
                  {b.schedule_start && b.schedule_end ? ` · 时段 ${b.schedule_start}–${b.schedule_end}` : ''}
                  {b.enabled === false ? '（已关闭）' : ''}
                </Typography>
              ))}
            </>
          );
        }
        case 'camera_health':
          return (
            <Typography>
              外圈遮挡比例 {task.algorithm_parameters?.cover_ratio ?? 0.25} ·
              持续 {task.algorithm_parameters?.seconds ?? 3} 秒
            </Typography>
          );
        case 'mouse_idle':
          return (
            <Typography>空闲阈值 {task.algorithm_parameters?.idle_seconds ?? 60} 秒</Typography>
          );
        case 'belt_broken':
          return (
            <>
              <Typography variant="subtitle2" gutterBottom>皮带破损检测参数：</Typography>
              <Grid container spacing={2}>
                <Grid item xs={12}>
                  <Typography>
                    最小异常面积：{task.algorithm_parameters.min_area_cm2} cm²
                  </Typography>
                </Grid>
                <Grid item xs={12}>
                  <Typography>
                    皮带宽度：{task.algorithm_parameters.calibration.belt_width} cm
                  </Typography>
                </Grid>
                {task.algorithm_parameters.calibration.image_data && (
                  <Grid item xs={12}>
                    <Typography gutterBottom>标定图像：</Typography>
                    <Box sx={{ position: 'relative', width: '100%', maxWidth: 800 }}>
                      <img
                        src={task.algorithm_parameters.calibration.image_data}
                        alt="Calibration"
                        style={{ width: '100%', height: 'auto' }}
                      />
                      {/* 绘制标定点 */}
                      <svg
                        style={{
                          position: 'absolute',
                          top: 0,
                          left: 0,
                          width: '100%',
                          height: '100%',
                          pointerEvents: 'none'
                        }}
                      >
                        {task.algorithm_parameters.calibration.points.map((point, index) => (
                          <circle
                            key={index}
                            cx={`${point.x * 100 / task.algorithm_parameters.calibration.frame_size.width}%`}
                            cy={`${point.y * 100 / task.algorithm_parameters.calibration.frame_size.height}%`}
                            r="5"
                            fill="red"
                            stroke="white"
                          />
                        ))}
                        {task.algorithm_parameters.calibration.points.length === 2 && (
                          <line
                            x1={`${task.algorithm_parameters.calibration.points[0].x * 100 / task.algorithm_parameters.calibration.frame_size.width}%`}
                            y1={`${task.algorithm_parameters.calibration.points[0].y * 100 / task.algorithm_parameters.calibration.frame_size.height}%`}
                            x2={`${task.algorithm_parameters.calibration.points[1].x * 100 / task.algorithm_parameters.calibration.frame_size.width}%`}
                            y2={`${task.algorithm_parameters.calibration.points[1].y * 100 / task.algorithm_parameters.calibration.frame_size.height}%`}
                            stroke="red"
                            strokeWidth="2"
                          />
                        )}
                      </svg>
                    </Box>
                  </Grid>
                )}
              </Grid>
            </>
          );
        case 'belt_deviation_detection':
        case 'belt_deviation_detecion':
          return (
            <>
              <Typography variant="subtitle2" gutterBottom>检测参数：</Typography>
              <Grid container spacing={2}>
                <Grid item xs={12}>
                  <Typography>
                    边界线间距离：{task.algorithm_parameters.calibration.boundary_distance} cm
                  </Typography>
                </Grid>
                <Grid item xs={12}>
                  <Typography>
                    跑偏报警阈值：{task.algorithm_parameters.calibration.deviation_threshold} cm
                  </Typography>
                </Grid>
                {task.algorithm_parameters.calibration.image_data && (
                  <Grid item xs={12}>
                    <Typography gutterBottom>标定图像：</Typography>
                    <Box sx={{ position: 'relative', width: '100%', maxWidth: 800 }}>
                      <img
                        src={task.algorithm_parameters.calibration.image_data}
                        alt="Calibration"
                        style={{ width: '100%', height: 'auto' }}
                      />
                      {/* 绘制标定线 */}
                      <svg
                        style={{
                          position: 'absolute',
                          top: 0,
                          left: 0,
                          width: '100%',
                          height: '100%',
                          pointerEvents: 'none'
                        }}
                      >
                        {task.algorithm_parameters.calibration.boundary_lines.map((line, index) => (
                          <g key={index}>
                            <line
                              x1={`${line[0].x * 100 / task.algorithm_parameters.calibration.frame_size.width}%`}
                              y1={`${line[0].y * 100 / task.algorithm_parameters.calibration.frame_size.height}%`}
                              x2={`${line[1].x * 100 / task.algorithm_parameters.calibration.frame_size.width}%`}
                              y2={`${line[1].y * 100 / task.algorithm_parameters.calibration.frame_size.height}%`}
                              stroke={index === 0 ? "blue" : "red"}
                              strokeWidth="2"
                            />
                            {line.map((point, pointIndex) => (
                              <circle
                                key={pointIndex}
                                cx={`${point.x * 100 / task.algorithm_parameters.calibration.frame_size.width}%`}
                                cy={`${point.y * 100 / task.algorithm_parameters.calibration.frame_size.height}%`}
                                r="5"
                                fill="yellow"
                                stroke="white"
                              />
                            ))}
                          </g>
                        ))}
                      </svg>
                    </Box>
                  </Grid>
                )}
              </Grid>
            </>
          );
        default:
          return null;
      }
    })();

    return (
      <>
        {labelsUI}
        {specificContent}
      </>
    );
  };

  // 渲染算法特定参数
  const renderExamPipelineParams = () => {
    const odAlgorithm = algorithms.find((item) => item.id === formData.od_algorithm_id);
    const poseAlgorithm = algorithms.find((item) => item.id === formData.pose_algorithm_id);
    const patchParams = (nextParams) => setFormData((prev) => ({
      ...prev,
      algorithm_parameters: nextParams,
    }));
    return (
      <>
        {odAlgorithm && (
          <Grid item xs={12}>
            <DetectionRulesEditor
              cameraId={formData.cameraId}
              algorithm={odAlgorithm}
              algorithmParameters={formData.algorithm_parameters}
              catalogPresets={catalog?.od_scene_presets}
              taskConfidence={formData.confidence}
              labelmap={odAlgorithm.model_labelmap}
              highlightMissing={submitAttempted}
              onChange={patchParams}
            />
          </Grid>
        )}
        {poseAlgorithm && (
          <Grid item xs={12}>
            <PoseBehaviorEditor
              algorithm={poseAlgorithm}
              algorithmParameters={formData.algorithm_parameters}
              catalogPresets={catalog?.pose_scene_presets}
              taskConfidence={formData.confidence}
              cameraId={formData.cameraId}
              excludePresetIds={['smart_glasses', 'smart_watch']}
              onChange={patchParams}
            />
          </Grid>
        )}
        {odAlgorithm && poseAlgorithm && (
          <Grid item xs={12}>
            <FusionScenesEditor
              algorithmParameters={formData.algorithm_parameters}
              catalogPresets={catalog?.fusion_scene_presets}
              taskConfidence={formData.confidence}
              labelmap={odAlgorithm.model_labelmap}
              allowedLabelIds={odAlgorithm.labels}
              highlightMissing={submitAttempted}
              onChange={patchParams}
            />
          </Grid>
        )}
      </>
    );
  };

  const renderAlgorithmSpecificParams = () => {
    if (isExamPipeline) return renderExamPipelineParams();
    if (!formData.algorithm_id) return null;

    const algorithm = algorithms.find(a => a.id === formData.algorithm_id);
    if (!algorithm) return null;
    const engine = algorithm.engine || algorithm.type;
    const editor = algorithm.parameter_schema?.ui?.editor;

    if (engine === 'object_detection' || editor === 'detection_rules') {
      return (
        <Grid container spacing={2}>
          <Grid item xs={12}>
            <DetectionRulesEditor
              cameraId={formData.cameraId}
              algorithm={algorithm}
              algorithmParameters={formData.algorithm_parameters}
              catalogPresets={catalog?.od_scene_presets}
              taskConfidence={formData.confidence}
              labelmap={algorithm.model_labelmap}
              highlightMissing={submitAttempted}
              onChange={(nextParams) => setFormData((prev) => ({
                ...prev,
                algorithm_parameters: nextParams,
              }))}
            />
          </Grid>
        </Grid>
      );
    }
    if (engine === 'pose_behavior' || editor === 'pose_behavior') {
      return (
        <PoseBehaviorEditor
          algorithm={algorithm}
          algorithmParameters={formData.algorithm_parameters}
          catalogPresets={catalog?.pose_scene_presets}
          taskConfidence={formData.confidence}
          cameraId={formData.cameraId}
          onChange={(nextParams) => setFormData((prev) => ({
            ...prev,
            algorithm_parameters: nextParams,
          }))}
        />
      );
    }
    if (engine === 'camera_health' || editor === 'camera_health') {
      return (
        <Grid container spacing={2}>
          <Grid item xs={12} md={4}>
            <TextField
              fullWidth
              type="number"
              label="外圈遮挡比例"
              value={formData.algorithm_parameters?.cover_ratio ?? 0.25}
              onChange={(e) => setFormData({
                ...formData,
                algorithm_parameters: {
                  ...formData.algorithm_parameters,
                  cover_ratio: parseFloat(e.target.value),
                },
              })}
              inputProps={{ min: 0.05, max: 1, step: 0.05 }}
              helperText="只看最外一圈格子。发平、没有纹理的占比超过此值即告警，默认每天 08:00–18:00"
            />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField
              fullWidth
              type="number"
              label="持续秒数"
              value={formData.algorithm_parameters?.seconds ?? 3}
              onChange={(e) => setFormData({
                ...formData,
                algorithm_parameters: {
                  ...formData.algorithm_parameters,
                  seconds: parseFloat(e.target.value),
                },
              })}
              inputProps={{ min: 1, step: 1 }}
            />
          </Grid>
        </Grid>
      );
    }
    if (engine === 'mouse_idle' || editor === 'mouse_idle') {
      return (
        <Grid container spacing={2}>
          <Grid item xs={12} md={4}>
            <TextField
              fullWidth
              type="number"
              label="无鼠标操作时长(秒)"
              value={formData.algorithm_parameters?.idle_seconds ?? 60}
              onChange={(e) => setFormData({
                ...formData,
                algorithm_parameters: {
                  ...formData.algorithm_parameters,
                  idle_seconds: parseFloat(e.target.value),
                },
              })}
              inputProps={{ min: 10, step: 1 }}
              helperText="边缘需写入鼠标活动时间戳文件"
            />
          </Grid>
        </Grid>
      );
    }
    if (engine === 'belt_broken') {
      return (
        <Grid item xs={12} md={6}>
          <TextField
            fullWidth
            type="number"
            label="最小异常面积(cm²)"
            value={formData.algorithm_parameters.min_area_cm2}
            onChange={(e) => setFormData({
              ...formData,
              algorithm_parameters: {
                ...formData.algorithm_parameters,
                min_area_cm2: parseInt(e.target.value)
              }
            })}
            inputProps={{ min: 1 }}
          />
        </Grid>
      );
    }
    return null;
  };


  const previewingTask = previewTask
    ? (tasks.find((item) => item.id === previewTask.id) || previewTask)
    : null;

  const filteredTasks = tasks.filter(t => {
    // 1. By Node
    if (filterNodeId === 'unassigned' && t.edge_node_id) return false;
    if (filterNodeId !== 'all' && filterNodeId !== 'unassigned' && t.edge_node_id !== filterNodeId) return false;

    // 2. By Status
    if (filterStatus !== 'all' && t.status !== filterStatus) return false;

    // 3. By Search Query
    if (searchQuery && !t.name.toLowerCase().includes(searchQuery.toLowerCase())) return false;

    return true;
  });

  return (
    <>
    <ScrollableDataPage
      header={(
        <Box sx={{ mb: 2 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <Typography variant="h5" sx={{ fontWeight: 'bold' }}>调度任务中心</Typography>
          <Button
            variant="contained"
            startIcon={<Add />}
            onClick={() => {
              resetForm();
              setOpenDialog(true);
            }}
          >
            添加任务
          </Button>
        </div>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          驾考可以建一个混合任务，同一路视频里同时配置检测场景和姿态场景。摄像头遮挡、识别眼镜、识别手表在目标检测场景里。拍摄题目和点击手表在混合任务的融合场景里。
        </Typography>

        {/* 高级过滤栏 */}
        <Paper sx={{ p: 2, display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
          <TextField
            size="small"
            placeholder="搜索任务名称..."
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <Search fontSize="small" />
                </InputAdornment>
              ),
            }}
            sx={{ minWidth: 220}}
          />

          <Select
            size="small"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            displayEmpty
            sx={{ minWidth: 150 }}
          >
            <MenuItem value="all">运行状态 (全部)</MenuItem>
            <MenuItem value="stopped">🔴 已停止 (Stopped)</MenuItem>
            <MenuItem value="waiting">⏳ 等待节点上线 (Waiting)</MenuItem>
            <MenuItem value="starting">🟡 启动中 (Starting)</MenuItem>
            <MenuItem value="running">🟢 运行中 (Running)</MenuItem>
            <MenuItem value="error">⚠️ 出错 (Error)</MenuItem>
            <MenuItem value="failed">⚠️ 启动失败 (Failed)</MenuItem>
          </Select>

          <Select
            size="small"
            value={filterNodeId}
            onChange={(e) => setFilterNodeId(e.target.value)}
            displayEmpty
            sx={{ minWidth: 220 }}
          >
            <MenuItem value="all">节点 (全部)</MenuItem>
            <MenuItem value="unassigned">未分配节点的任务</MenuItem>
            {nodes.map(node => (
              <MenuItem key={node.id} value={node.id}>
                🖥️ {node.name}
              </MenuItem>
            ))}
          </Select>
        </Paper>
        </Box>
      )}
    >
        <TableContainer component={Paper} sx={scrollTableContainerSx}>
          <Table stickyHeader>
            <TableHead>
              <TableRow>
                <TableCell sx={{ width: 64 }}>序号</TableCell>
                <TableCell>名称</TableCell>
                <TableCell>视频源</TableCell>
                <TableCell>算力节点</TableCell>
                <TableCell>算法</TableCell>
                <TableCell>场景</TableCell>
                <TableCell>状态</TableCell>
                <TableCell>操作</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {filteredTasks.map((task, index) => (
                <TableRow key={task.id}>
                  <TableCell>{index + 1}</TableCell>
                  <TableCell>
                    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                      <span>{task.name}</span>
                      {task.schedule_start && task.schedule_end && (
                        <Chip
                          size="small"
                          label={`定时 ${task.schedule_start}–${task.schedule_end}${task.schedule_paused ? ' · 已暂停' : ''}`}
                          color={task.schedule_paused ? 'default' : 'info'}
                          variant="outlined"
                        />
                      )}
                    </Box>
                  </TableCell>
                  <TableCell>
                    {(() => {
                      const cam = cameras.find(c => c.id === task.cameraId);
                      if (!cam) return '';
                      return cam.mount_position_label
                        ? `${cam.name}（${cam.mount_position_label}）`
                        : cam.name;
                    })()}
                  </TableCell>
                  <TableCell>{nodes.find(n => n.id === task.edge_node_id)?.name || "无"}</TableCell>
                  <TableCell>{taskAlgorithmLabel(task, algorithms)}</TableCell>
                  <TableCell>
                    {(() => {
                      const scenes = getTaskSceneNames(task);
                      if (scenes.length === 0) return '-';
                      return (
                        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                          {scenes.map((name, idx) => (
                            <Chip key={`${task.id}-${idx}-${name}`} size="small" label={name} variant="outlined" />
                          ))}
                        </Box>
                      );
                    })()}
                  </TableCell>
                  <TableCell>
                    <Typography variant="body2">{taskStatusLabel(task.status)}</Typography>
                    {task.status_message && ['stopped', 'error', 'failed'].includes(task.status) && (
                      <Typography
                        variant="caption"
                        color="text.secondary"
                        display="block"
                        sx={{ maxWidth: 240, whiteSpace: 'normal' }}
                      >
                        停止原因：{task.status_message}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell>
                    <IconButton onClick={() => handleEdit(task)}>
                      <Edit />
                    </IconButton>
                    <IconButton onClick={() => handleDelete(task.id)}>
                      <Delete />
                    </IconButton>
                    {isTaskActive(task.status) ? (
                      <IconButton onClick={() => handleStopDetection(task)}>
                        <Stop />
                      </IconButton>
                    ) : (
                      <IconButton onClick={() => handleStartDetection(task)}>
                        <PlayArrow />
                      </IconButton>
                    )}
                    {taskPreviewEngines(task).length > 0 && (
                      <Button size="small" variant="outlined" onClick={() => setPreviewTask(task)} sx={{ mx: 0.5 }}>
                        预览
                      </Button>
                    )}
                    <IconButton onClick={() => handleViewDetail(task)}>
                      <Info />
                    </IconButton>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
    </ScrollableDataPage>

      <Dialog open={openDialog} onClose={() => setOpenDialog(false)} maxWidth="md" fullWidth>
        <DialogTitle>
          {editingTask ? '编辑任务' : '创建任务'}
        </DialogTitle>
        <DialogContent>
          <Grid container spacing={2}>
            {formError && (
              <Grid item xs={12}>
                <Alert severity="error">{formError}</Alert>
              </Grid>
            )}
            <Grid item xs={12} md={6}>
              <FormControl fullWidth error={submitAttempted && !formData.edge_node_id}>
              <Select
                fullWidth
                value={formData.edge_node_id || ''}
                onChange={(e) => {
                  const edge_node_id = e.target.value;
                  setFormData((prev) => ({
                    ...prev,
                    edge_node_id,
                    cameraId: '',
                  }));
                }}
                displayEmpty
              >
                <MenuItem value="">选择运算节点</MenuItem>
                {nodes.map(node => (
                  <MenuItem key={node.id} value={node.id}>
                    {node.name} ({node.status === 'online' ? '🟢 在线' : '🔴 离线'})
                  </MenuItem>
                ))}
              </Select>
              </FormControl>
            </Grid>

            <Grid item xs={12} md={6}>
              {(() => {
                const ids = getNodeBoundCameraIds();
                if (!ids) return null;
                const nodeName = nodes.find(
                  n => String(n.id) === String(formData.edge_node_id),
                )?.name || '该节点';
                if (ids.length === 0) {
                  return (
                    <Alert severity="warning" sx={{ mb: 1 }}>
                      {nodeName}尚未绑定视频源，请先在节点管理中绑定视频源。
                    </Alert>
                  );
                }
                return (
                  <Alert severity="info" sx={{ mb: 1 }}>
                    {nodeName} 已绑定 {ids.length} 个可用视频源；此处默认仅展示这些视频源（你仍可切换节点来改变范围）。
                  </Alert>
                );
              })()}
              <FormControl fullWidth error={submitAttempted && !formData.cameraId}>
              <Select
                fullWidth
                value={formData.cameraId}
                onChange={(e) => setFormData({ ...formData, cameraId: e.target.value })}
                displayEmpty
                disabled={!formData.edge_node_id}
              >
                <MenuItem value="">{formData.edge_node_id ? '选择视频源' : '请先选择运算节点'}</MenuItem>
                {(() => {
                  const boundIds = getNodeBoundCameraIds();
                  const filtered = Array.isArray(boundIds)
                    ? cameras.filter(c => boundIds.some(id => String(id) === String(c.id)))
                    : cameras;
                  return filtered.map(camera => (
                    <MenuItem key={camera.id} value={camera.id}>
                      {camera.mount_position_label
                        ? `${camera.name}（${camera.mount_position_label}）`
                        : camera.name}
                    </MenuItem>
                  ));
                })()}
              </Select>
              </FormControl>
            </Grid>

            <Grid item xs={12}>
              <TextField
                fullWidth
                label="任务名称"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                margin="normal"
                error={submitAttempted && !String(formData.name || '').trim()}
              />
            </Grid>

            <Grid item xs={12} md={6}>
              <Select
                fullWidth
                value={formData.pipeline || 'single'}
                onChange={(e) => {
                  const pipeline = e.target.value;
                  setFormError('');
                  setFormData((prev) => ({
                    ...prev,
                    pipeline,
                    algorithm_id: '',
                    od_algorithm_id: '',
                    pose_algorithm_id: '',
                    algorithm_parameters: {
                      ...(prev.algorithm_parameters || {}),
                      rules: [],
                      behaviors: [],
                      fusions: [],
                    },
                  }));
                }}
              >
                <MenuItem value="single">单算法</MenuItem>
                <MenuItem value="exam">混合（检测 + 姿态）</MenuItem>
              </Select>
            </Grid>

            {isExamPipeline ? (
              <>
                <Grid item xs={12} md={6}>
                  <FormControl fullWidth error={submitAttempted && !formData.od_algorithm_id && !formData.pose_algorithm_id}>
                  <Select
                    fullWidth
                    value={formData.od_algorithm_id || ''}
                    onChange={(e) => {
                      setFormError('');
                      setFormData((prev) => ({
                        ...prev,
                        od_algorithm_id: e.target.value,
                        algorithm_parameters: {
                          ...(prev.algorithm_parameters || {}),
                          rules: [],
                          fusions: [],
                        },
                      }));
                    }}
                    displayEmpty
                  >
                    <MenuItem value="">目标检测算法（可选）</MenuItem>
                    {odAlgorithms.map((algorithm) => (
                      <MenuItem key={algorithm.id} value={algorithm.id}>{algorithm.name}</MenuItem>
                    ))}
                  </Select>
                  </FormControl>
                </Grid>
                <Grid item xs={12} md={6}>
                  <FormControl fullWidth error={submitAttempted && !formData.od_algorithm_id && !formData.pose_algorithm_id}>
                  <Select
                    fullWidth
                    value={formData.pose_algorithm_id || ''}
                    onChange={(e) => {
                      setFormError('');
                      setFormData((prev) => ({
                        ...prev,
                        pose_algorithm_id: e.target.value,
                        algorithm_parameters: {
                          ...(prev.algorithm_parameters || {}),
                          behaviors: [],
                        },
                      }));
                    }}
                    displayEmpty
                  >
                    <MenuItem value="">姿态算法（可选）</MenuItem>
                    {poseAlgorithms.map((algorithm) => (
                      <MenuItem key={algorithm.id} value={algorithm.id}>{algorithm.name}</MenuItem>
                    ))}
                  </Select>
                  </FormControl>
                </Grid>
                <Grid item xs={12}>
                  <Alert severity="info">
                    识别眼镜、识别手表可以只加在检测场景里。AI智能眼镜拍摄题目、智能手表作弊检测是融合场景，需要同时选择目标检测和姿态，并指定类别。智能手表默认点击 1 次即有作弊嫌疑。
                  </Alert>
                  {cameraShareWarning(tasks, formData, editingTask) && (
                    <Alert severity="warning" sx={{ mt: 1 }}>
                      {cameraShareWarning(tasks, formData, editingTask)}
                    </Alert>
                  )}
                </Grid>
              </>
            ) : (
            <Grid item xs={12} md={6}>
              <FormControl fullWidth error={submitAttempted && !formData.algorithm_id}>
              <Select
                fullWidth
                value={formData.algorithm_id}
                onChange={(e) => {
                  const algId = e.target.value;
                  const selectedAlg = algorithms.find(a => a.id === algId);
                  const engine = selectedAlg?.engine || selectedAlg?.type;
                  setFormError('');
                  setFormData(prev => {
                    const prevAlg = algorithms.find(a => a.id === prev.algorithm_id);
                    const prevEngine = prevAlg?.engine || prevAlg?.type;
                    const params = mergeAlgoDefaults(selectedAlg, {
                      labels: selectedAlg?.labels || [],
                      rules: undefined,
                      behaviors: undefined,
                    });
                    const defaults = cameraOcclusionSchedule(catalog);
                    let schedule_start = prev.schedule_start || '';
                    let schedule_end = prev.schedule_end || '';
                    if (engine === 'camera_health') {
                      if (!schedule_start && !schedule_end) {
                        schedule_start = defaults.schedule_start;
                        schedule_end = defaults.schedule_end;
                      }
                      if (params.cover_ratio == null || params.cover_ratio === '') {
                        params.cover_ratio = 0.25;
                      }
                    } else if (
                      prevEngine === 'camera_health'
                      && schedule_start === defaults.schedule_start
                      && schedule_end === defaults.schedule_end
                    ) {
                      schedule_start = '';
                      schedule_end = '';
                    }
                    return {
                      ...prev,
                      algorithm_id: algId,
                      schedule_start,
                      schedule_end,
                      algorithm_parameters: params,
                    };
                  });
                }}
                displayEmpty
              >
                <MenuItem value="">选择算法（按引擎，仅已发布）</MenuItem>
                {taskAlgorithms.map(algorithm => (
                  <MenuItem key={algorithm.id} value={algorithm.id}>
                    {algorithm.name}
                    {isSuperAdmin && algorithm.engine ? ` · ${algorithm.engine}` : ''}
                  </MenuItem>
                ))}
              </Select>
              </FormControl>
              {(() => {
                const selectedAlg = selectedAlgorithm;
                if (!selectedAlg) {
                  if (algorithms.length > 0 && taskAlgorithms.length === 0) {
                    return (
                      <Alert severity="warning" sx={{ mt: 1 }}>
                        当前没有已发布的算法。请先到「算法」页绑定模型并发布。
                      </Alert>
                    );
                  }
                  return null;
                }
                if (selectedAlg.published !== true) {
                  return (
                    <Alert severity="error" sx={{ mt: 1 }}>
                      该算法未发布，无法创建任务。请先在「算法」页发布。
                    </Alert>
                  );
                }
                if (
                  selectedAlg.needs_model
                  && Object.prototype.hasOwnProperty.call(selectedAlg, 'model_id')
                  && !selectedAlg.model_id
                ) {
                  return (
                    <Alert severity="error" sx={{ mt: 1 }}>
                      该算法未绑定模型。姿态任务请先绑定 Pose 模型后再发布。
                    </Alert>
                  );
                }
                const engine = selectedAlg.engine || selectedAlg.type;
                const tip = engine === 'object_detection'
                  ? '可在下方添加多条检测场景，包括眼镜、手表和摄像头遮挡。拍摄题目、点击手表请用混合任务。人员滞留、聚集请在姿态场景里添加。'
                  : engine === 'pose_behavior'
                    ? '可在下方添加多个姿态场景。拍摄题目、点击手表请用混合任务；只检出眼镜或手表请用目标检测。'
                    : null;
                if (!tip) return null;
                return <Alert severity="info" sx={{ mt: 1 }}>{tip}</Alert>;
              })()}
            </Grid>
            )}

            <Grid item xs={12} md={6}>
              <TextField
                fullWidth
                type="number"
                label="置信度"
                value={formData.confidence}
                onChange={(e) => setFormData({ ...formData, confidence: parseFloat(e.target.value) })}
                inputProps={{ step: 0.1, min: 0, max: 1 }}
                helperText="场景未单独设置时使用；场景有值时以场景为准"
              />
            </Grid>

            <Grid item xs={12} md={6}>
              <TextField
                fullWidth
                type="number"
                label="告警间隔(秒)"
                value={formData.alertThreshold}
                onChange={(e) => setFormData({ ...formData, alertThreshold: parseInt(e.target.value) })}
                inputProps={{ min: 1 }}
              />
            </Grid>

            <Grid item xs={12} md={6}>
              <TextField
                fullWidth
                type="time"
                label="任务运行开始"
                value={formData.schedule_start || ''}
                onChange={(e) => setFormData({ ...formData, schedule_start: e.target.value })}
                InputLabelProps={{ shrink: true }}
                inputProps={{ step: 60 }}
                helperText="设置起止后为定时任务，每天自动运行"
              />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField
                fullWidth
                type="time"
                label="任务运行结束"
                value={formData.schedule_end || ''}
                onChange={(e) => setFormData({ ...formData, schedule_end: e.target.value })}
                InputLabelProps={{ shrink: true }}
                inputProps={{ step: 60 }}
                helperText={
                  formData.schedule_start && formData.schedule_end
                    ? '已设为定时任务（场景时段优先）'
                    : '留空则需手动启停'
                }
              />
            </Grid>

            {renderAlgorithmSpecificParams()}

            <Grid item xs={12}>
              {renderCalibrationTool()}
            </Grid>

          </Grid>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenDialog(false)}>取消</Button>
          <Button onClick={editingTask ? handleUpdate : handleCreate} variant="contained">
            {editingTask ? '更新' : '创建'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* 详情对话框 */}
      <Dialog
        open={openDetailDialog}
        onClose={() => setOpenDetailDialog(false)}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>任务详情</DialogTitle>
        <DialogContent>
          {selectedTask && (
            <Grid container spacing={3}>
              <Grid item xs={12}>
                <Typography variant="subtitle1">基本信息</Typography>
                <Divider sx={{ my: 1 }} />
                <Grid container spacing={2}>
                  <Grid item xs={12} md={6}>
                    <Typography>
                      任务名称：{selectedTask.name}
                    </Typography>
                  </Grid>
                  <Grid item xs={12} md={6}>
                    <Typography>
                      视频源：{cameras.find(c => c.id === selectedTask.cameraId)?.name}
                    </Typography>
                  </Grid>
                  <Grid item xs={12} md={6}>
                    <Typography>
                      算法：{taskAlgorithmLabel(selectedTask, algorithms)}
                    </Typography>
                  </Grid>
                  <Grid item xs={12} md={6}>
                    <Typography>
                      置信度：{selectedTask.confidence}
                    </Typography>
                  </Grid>
                  <Grid item xs={12} md={6}>
                    <Typography>
                      告警间隔：{selectedTask.alertThreshold}秒
                    </Typography>
                  </Grid>
                </Grid>
              </Grid>

              <Grid item xs={12}>
                <Typography variant="subtitle1">算法参数</Typography>
                <Divider sx={{ my: 1 }} />
                {renderAlgorithmParams(selectedTask)}
              </Grid>
            </Grid>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpenDetailDialog(false)}>关闭</Button>
        </DialogActions>
      </Dialog>

      <DetectionPreviewDialog task={previewingTask} onClose={() => setPreviewTask(null)} />
    </>
  );
}

export default Tasks; 
