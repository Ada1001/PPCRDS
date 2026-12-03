<script setup>
import DataBasic from './components/DataBasic.vue'
import DataWaves from './components/DataWaves.vue'
import DataHR from './components/DataHR.vue'
import DataCamera from './components/DataCamera.vue'
import DataCognitive from './components/DataCognitive.vue'
import DataEmotionHistory from './components/DataEmotionHistory.vue'
import DataEmotion from './components/DataEmotion.vue'
import DataEEGTopography from './components/DataEEGTopography.vue'
import { useStore } from './stores'
import { onMounted, onUnmounted, ref, watch } from 'vue'
import io from 'socket.io-client'
import { readEmotionMode } from './utils/emotionMode'
import { decodePacket, loadRecording, createReplayCursor } from './utils/packetReplay'
import {
  animateOutlierCoordinates,
  generateOutlierCoordinates,
  isValidOutlierCoordinates
} from './utils/outlierCoordinates'
import {
  generateLoopingEmotion,
  normalizeEmotion,
  addEmotionRipple,
  generateZeroInputEmotion,
  EMOTION_SAMPLE_MS,
  EMOTION_WINDOW_MS,
  getEmotionWave
} from './utils/emotionSimulation'

const store = useStore()
const connectionState = ref(false)
const dataSource = ref('websocket')
const dataMode = ref(1)
const dialogVisible = ref(false)
const wsConfig = ref({
  host: '127.0.0.1',
  port: '8000'
})
let socket = null
// ✅ FIX F6: 保存 interval 引用，用于 onUnmounted 清理
let outlierSimulationInterval = null
let hasLiveCoordinates = false
let liveCoordinatesBaseline = null
let emotionSimulationInterval = null
let liveEmotion = null
let liveEmotionIsZero = false
let emotionModeTimeout = null
let disposed = false
let replayInterval = null
let replayGeneration = 0
const emotionStartedAt = Date.now()
let emotionPhase = 0

const cameraNormalIconSrc = '/src/assets/camera.svg'
const cameraPressedIconSrc = '/src/assets/camera_pressed.svg'
let cameraIcon = ref(cameraNormalIconSrc)

function updateEmotionDisplay(emotion, timestamp = Date.now()) {
  store.$patch(state => {
    state.emotion = emotion
    emotion.forEach((probability, index) => {
      const history = state.emotionHistoryWithTime[index]
      history.push({ value: [timestamp, probability] })
      while (history.length && history[0].value[0] < timestamp - EMOTION_WINDOW_MS) history.shift()
      const maxSamples = EMOTION_WINDOW_MS / EMOTION_SAMPLE_MS + 1
      if (history.length > maxSamples) history.splice(0, history.length - maxSamples)
    })
  })
}

function initializeEmotionDisplay() {
  liveEmotion = null
  liveEmotionIsZero = false
  store.$patch({ emotion: [], emotionHistoryWithTime: [[], [], [], [], []] })
  if (!store.emotionSimulation) return
  const now = Date.now()
  for (let offset = -EMOTION_WINDOW_MS; offset <= 0; offset += EMOTION_SAMPLE_MS) {
    const elapsed = now + offset - emotionStartedAt
    updateEmotionDisplay(addEmotionRipple(generateLoopingEmotion(elapsed), elapsed), now + offset)
  }
}

async function restartReplay() {
  const generation = ++replayGeneration
  if (replayInterval !== null) clearInterval(replayInterval)
  replayInterval = null
  if (dataMode.value === 0 || disposed) return
  try {
    const recording = await loadRecording()
    if (disposed || generation !== replayGeneration || dataMode.value === 0) return
    const advance = createReplayCursor(recording, raw => {
      try { dispatch_data(decodePacket(raw)) }
      catch (error) { console.warn('Skipping invalid recorded packet', error) }
    })
    const startedAt = performance.now()
    advance(0)
    replayInterval = setInterval(() => advance(performance.now() - startedAt), 20)
  } catch (error) {
    console.error('Cannot load local recording; run npm run record:data first.', error)
  }
}

watch(dataMode, () => {
  initializeEmotionDisplay()
  hasLiveCoordinates = false
  liveCoordinatesBaseline = null
  restartReplay()
})

function updateEmotionAndOutliers() {
  if (dataMode.value !== 0) return
  emotionPhase += 0.28
  const emotionWave = getEmotionWave(emotionPhase)

  if (hasLiveCoordinates && dataSource.value === 'websocket') {
    store.coordinates = animateOutlierCoordinates(liveCoordinatesBaseline, emotionWave)
  } else {
    store.coordinates = generateOutlierCoordinates(emotionWave)
  }
}

function dispatch_data(data) {
  if (dataSource.value !== 'websocket') return

  if (data.hasOwnProperty('heartRate'))   { store.heartRate   = data.heartRate   }
  if (data.hasOwnProperty('respiration')) { store.respiration = data.respiration }
  if (data.hasOwnProperty('leftEnergy'))  { store.leftEnergy  = data.leftEnergy  }
  if (data.hasOwnProperty('ECG'))         { store.ECG         = normalize(data.ECG)   }
  if (data.hasOwnProperty('RESP'))        { store.RESP        = normalize(data.RESP)  }
  if (data.hasOwnProperty('EDA'))         { store.EDA         = normalize(data.EDA)   }
  if (data.hasOwnProperty('PULSE'))       { store.PULSE       = normalize(data.PULSE) }
  if (data.hasOwnProperty('mean'))        { store.mean        = data.mean     }
  if (data.hasOwnProperty('variance'))    { store.variance    = data.variance }
  if (data.hasOwnProperty('value'))       { store.value       = data.value   }

  // ✅ FIX F1: 字段名与后端同步，统一使用 coordinates
  if (data.hasOwnProperty('coordinates') && isValidOutlierCoordinates(data.coordinates)) {
    liveCoordinatesBaseline = data.coordinates.map(point => [Number(point[0]), Number(point[1])])
    store.coordinates = liveCoordinatesBaseline
    hasLiveCoordinates = true
  }

  if (data.hasOwnProperty('cognitiveLoad')) { store.cognitiveLoad = data.cognitiveLoad }
  if (data.hasOwnProperty('vigilance'))     { store.vigilance     = data.vigilance     }

  if (data.hasOwnProperty('emotion') && !store.emotionSimulation) {
    const emotion = normalizeEmotion(data.emotion)
    if (emotion) {
      liveEmotion = emotion
      liveEmotionIsZero = data.emotion.every(value => value === 0)
      const elapsed = Date.now() - emotionStartedAt
      updateEmotionDisplay(liveEmotionIsZero ? generateZeroInputEmotion(elapsed) : addEmotionRipple(emotion, elapsed))
    }
  }

  if (data.hasOwnProperty('video'))          { store.videoBuffer    = data.video          }
  if (data.hasOwnProperty('topography'))     { store.topography     = data.topography     }
  if (data.hasOwnProperty('topographyJpeg')) { store.topographyJpeg = data.topographyJpeg }
}

function normalize(data) {
  const min = Math.min(...data)
  const max = Math.max(...data)
  if (max === min) return data.map(() => 0)  // 防止全相同数据除以 0
  return data.map(value => value - min)
}

function connectWebSocket(host, port) {
  if (socket != null) {
    socket.close()
    socket = null
  }
  hasLiveCoordinates = false
  liveCoordinatesBaseline = null
  if (!store.emotionSimulation) initializeEmotionDisplay()
  console.log('Connecting to WebSocket server:', host, port)
  socket = io('http://' + host + ':' + port, {
    // ✅ FIX F5: 开启自动重连，最多尝试 5 次，间隔递增
    reconnection: true,
    reconnectionAttempts: 5,
    reconnectionDelay: 1000,
    reconnectionDelayMax: 5000,
  })

  socket.on('connect', () => {
    console.log('WebSocket connection established')
    connectionState.value = true
    refreshCamera()
  })

  socket.on('data', (msg) => {
    if (dataMode.value !== 0) return
    try {
      const data = decodePacket(msg)
      if (!data || typeof data !== 'object' || Array.isArray(data)) return
      dispatch_data(data)
    } catch (error) {
      console.warn('跳过无法解析的数据包，请检查发送端是否包含 NaN / Infinity。', error)
    }
  })

  socket.on('disconnect', (reason) => {
    console.log('WebSocket connection closed, reason:', reason)
    connectionState.value = false
  })

  // ✅ FIX F4: socket.io-client v4 的连接错误事件是 'connect_error'，不是 'error'
  socket.on('connect_error', (err) => {
    console.log('WebSocket connection error:', err.message)
    connectionState.value = false
  })

  socket.on('reconnect_attempt', (attempt) => {
    console.log(`WebSocket 重连尝试 #${attempt}`)
  })

  socket.on('reconnect_failed', () => {
    console.warn('WebSocket 重连失败，已达最大次数')
    connectionState.value = false
  })
}

async function refreshEmotionMode() {
  try {
    const mode = await readEmotionMode()
    if (!disposed) {
      store.emotionSimulation = mode === 2
      dataMode.value = mode
    }
  } catch (error) {
    // Keep the previous mode if the file is temporarily empty while saving.
    console.warn('Could not read emotion-mode.txt; keeping current mode.', error)
  }
}

async function pollEmotionMode() {
  await refreshEmotionMode()
  if (!disposed) emotionModeTimeout = setTimeout(pollEmotionMode, 1000)
}

onMounted(async () => {
  await refreshEmotionMode()
  if (disposed) return
  emotionModeTimeout = setTimeout(pollEmotionMode, 1000)
  connectWebSocket(wsConfig.value.host, wsConfig.value.port)

  initializeEmotionDisplay()
  restartReplay()
  emotionSimulationInterval = setInterval(() => {
    const now = Date.now()
    if (!store.emotionSimulation && liveEmotionIsZero) {
      updateEmotionDisplay(generateZeroInputEmotion(now - emotionStartedAt), now)
      return
    }
    const baseline = store.emotionSimulation ? generateLoopingEmotion(now - emotionStartedAt) : liveEmotion
    if (baseline) updateEmotionDisplay(addEmotionRipple(baseline, now - emotionStartedAt), now)
  }, EMOTION_SAMPLE_MS)
  updateEmotionAndOutliers()
  outlierSimulationInterval = setInterval(updateEmotionAndOutliers, 1000)

  // ✅ FIX F6: 保存 interval 引用

})

// ✅ FIX F6: 组件卸载时清理 interval 和 socket
onUnmounted(() => {
  disposed = true
  replayGeneration++
  if (replayInterval !== null) clearInterval(replayInterval)
  if (emotionModeTimeout !== null) clearTimeout(emotionModeTimeout)
  if (emotionSimulationInterval !== null) clearInterval(emotionSimulationInterval)
  if (outlierSimulationInterval !== null) {
    clearInterval(outlierSimulationInterval)
    outlierSimulationInterval = null
  }
  if (socket !== null) {
    socket.close()
    socket = null
  }
})

// ✅ 测试 (6)：refreshCamera 附加时间戳，强制浏览器跳过缓存
const refreshCamera = () => {
  const ts = new Date().getTime()
  store.videoSrc = `http://127.0.0.1:8000/video_feed?t=${ts}`

  // 开发期间可在控制台验证
  if (import.meta.env.DEV) {
    console.assert(
      store.videoSrc.includes(`t=${ts}`),
      '❌ FAIL: videoSrc 时间戳未正确附加'
    )
    console.log(`[CameraRefresh] ✅ videoSrc → ${store.videoSrc}`)
  }
}
</script>

<template>
  <div id="header">
    <div id="headerLeftLine"></div>
    <div id="headerTitle">多通道脑电与生理信号可视化监测平台软件</div>
    <div id="headerRightLine"></div>
  </div>
  <div id="infoBar">
    <div id="subjectInfo">
      <span>姓名：<span>张三</span></span>
      <span>年龄：<span>25</span></span>
      <span>实验编号：<span>001</span></span>
      <span>实验日期：<span>{{ new Date().toLocaleDateString() }}</span></span>
    </div>
    <div class="subjectInfoBorder"></div>
    <div id="status">
      <img v-if="connectionState === true"   src="./assets/connection_established.svg" @click="dialogVisible = true" />
      <img v-if="connectionState === false"  src="./assets/connection_lost.svg"        @click="dialogVisible = true" />
      <img
        :src="cameraIcon"
        @click="refreshCamera"
        @mousedown="cameraIcon = cameraPressedIconSrc"
        @mouseup="cameraIcon = cameraNormalIconSrc"
        @mouseleave="cameraIcon = cameraNormalIconSrc"
      />
    </div>
  </div>
  <div id="main">
    <div id="left" class="block">
      <div id="dataEEGTopography">
        <DataEEGTopography />
      </div>
      <div id="dataBasic">
        <DataBasic />
      </div>
      <div id="dataWaves">
        <DataWaves />
      </div>
    </div>
    <div id="middle" class="block">
      <div id="dataCamera">
        <DataCamera />
      </div>
      <div id="dataCognitive">
        <DataCognitive />
      </div>
    </div>
    <div id="right" class="block">
      <div id="dataHR">
        <DataHR />
      </div>
      <div id="dataEmotionHistory">
        <DataEmotionHistory />
      </div>
      <div id="dataEmotion">
        <DataEmotion />
      </div>
    </div>
  </div>

  <el-dialog v-model="dialogVisible" title="WebSocket配置" width="300">
    <el-form :model="wsConfig">
      <el-form-item label="地址">
        <el-input v-model="wsConfig.host" />
      </el-form-item>
      <el-form-item label="端口">
        <el-input v-model="wsConfig.port" />
      </el-form-item>
    </el-form>
    <template #footer>
      <div class="dialog-footer">
        <el-button @click="dialogVisible = false">关闭</el-button>
        <el-button
          type="primary"
          @click="connectWebSocket(wsConfig.host, wsConfig.port); dialogVisible = false"
        >
          连接
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
#header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
  margin: 10px 0;
  height: 30px;
}

#headerTitle {
  text-align: center;
  color: white;
  font-size: 24px;
  font-weight: bold;
  margin: 0 20px;
}

#headerLeftLine,
#headerRightLine {
  flex: 1;
  height: 3px;
  background-color: aquamarine;
}

#infoBar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  height: 30px;
  margin: 0 20px;
  width: calc(100% - 40px);
  position: relative;
}

#subjectInfo {
  color: white;
  font-size: 18px;
  padding: 0 10px;
  margin-left: 30px;
  height: 100%;
  width: 50%;
  position: relative;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.subjectInfoBorder {
  position: absolute;
  height: 100%;
  width: calc(60% + 20px);
  border: 1px solid aquamarine;
  border-bottom: none;
  box-sizing: border-box;
  transform: perspective(500px) rotateX(30deg) translate(0.9%, 0) scale(1, 1.2);
}

#status {
  height: 100%;
  border: 1px solid aquamarine;
  border-bottom: none;
  box-sizing: border-box;
  display: flex;
  justify-content: space-around;
  align-items: center;
}

#status img {
  width: 16px;
  margin: 0 5px;
  cursor: pointer;
}

#main {
  position: relative;
  height: calc(100vh - 90px);
  margin: 0 20px;
  display: flex;
  justify-content: space-between;
  border: 1px solid aquamarine;
  box-sizing: border-box;
}

#left,
#right,
#middle {
  height: 100%;
  box-sizing: border-box;
}

#left {
  width: 30%;
  border-right: 1px solid aquamarine;
}

#middle {
  width: 40%;
  border-right: 1px solid aquamarine;
}

#right {
  width: 30%;
}

#dataEEGTopography,
#dataBasic {
  border-bottom: 1px solid aquamarine;
  box-sizing: border-box;
}

#dataEEGTopography {
  height: 33%;
}

#dataBasic {
  height: 33%;
}

#dataWaves {
  height: 34%;
}

#dataCamera {
  height: 66%;
  border-bottom: 1px solid aquamarine;
  box-sizing: border-box;
}

#dataCognitive {
  height: 34%;
}

#dataHR,
#dataEmotionHistory {
  border-bottom: 1px solid aquamarine;
  box-sizing: border-box;
}

#dataHR {
  height: 33%;
}

#dataEmotionHistory {
  height: 33%;
}

#dataEmotion {
  height: 34%;
}
</style>
