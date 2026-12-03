<script setup>
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import {
  TitleComponent,
  TooltipComponent,
  LegendComponent,
  ToolboxComponent,
  GridComponent
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { computed, provide } from 'vue';
import VChart, { THEME_KEY } from 'vue-echarts';
import { graphic } from 'echarts';
import { useStore } from '../stores';

use([
  TitleComponent,
  TooltipComponent,
  LegendComponent,
  ToolboxComponent,
  GridComponent,
  LineChart,
  CanvasRenderer
])

provide(THEME_KEY, 'dark');

const store = useStore()

const option = computed(() => ({
  animationDurationUpdate: 220,
  animationEasingUpdate: 'linear',
  color: ['#80FFA5', '#00DDFF', '#37A2FF', '#FF4D4F', '#FFBF00'],
  tooltip: {
    trigger: 'axis',
    axisPointer: {
      type: 'cross',
      label: {
        backgroundColor: '#6a7985'
      }
    }
  },
  legend: {
    data: ['平静', '厌恶', '恐惧', '愤怒', '悲伤'],
    textStyle: {
      fontSize: 15
    },
    top: '0%'
  },
  grid: {
    left: '5%',
    right: '5%',
    bottom: '8%',
    top: '12%',
    containLabel: false
  },
  xAxis: [
    {
      type: 'time',
      boundaryGap: false,
      axisLabel: {
        formatter: function (value) {
          const date = new Date(value);
          const minutes = date.getMinutes().toString().padStart(2, '0');
          const seconds = date.getSeconds().toString().padStart(2, '0');
          return `${minutes}:${seconds}`;
        }
      }
    }
  ],
  yAxis: [
    {
      type: 'value',
      min: 0,
      max: 1,
      show: false
    },
    {
      type: 'value',
      show: false
    }
  ],
  series: [
    {
      name: '平静',
      type: 'line',
      stack: 'Total',
      smooth: 0.25,
      smoothMonotone: 'x',
      lineStyle: {
        width: 0
      },
      showSymbol: false,
      areaStyle: {
        opacity: 0.8,
        color: new graphic.LinearGradient(0, 0, 0, 1, [
          {
            offset: 0,
            color: 'rgb(128, 255, 165)'
          },
          {
            offset: 1,
            color: 'rgb(1, 191, 236)'
          }
        ])
      },
      emphasis: {
        focus: 'series'
      },
      data: store.emotionHistoryWithTime[0]
    },
    {
      name: '厌恶',
      type: 'line',
      stack: 'Total',
      smooth: 0.25,
      smoothMonotone: 'x',
      lineStyle: {
        width: 0
      },
      showSymbol: false,
      areaStyle: {
        opacity: 0.8,
        color: new graphic.LinearGradient(0, 0, 0, 1, [
          {
            offset: 0,
            color: 'rgb(0, 221, 255)'
          },
          {
            offset: 1,
            color: 'rgb(77, 119, 255)'
          }
        ])
      },
      emphasis: {
        focus: 'series'
      },
      data: store.emotionHistoryWithTime[1]
    },
    {
      name: '恐惧',
      type: 'line',
      stack: 'Total',
      smooth: 0.25,
      smoothMonotone: 'x',
      lineStyle: {
        width: 0
      },
      showSymbol: false,
      areaStyle: {
        opacity: 0.8,
        color: new graphic.LinearGradient(0, 0, 0, 1, [
          {
            offset: 0,
            color: 'rgb(55, 162, 255)'
          },
          {
            offset: 1,
            color: 'rgb(116, 21, 219)'
          }
        ])
      },
      emphasis: {
        focus: 'series'
      },
      data: store.emotionHistoryWithTime[2]
    },
    {
      name: '愤怒',
      type: 'line',
      stack: 'Total',
      smooth: 0.25,
      smoothMonotone: 'x',
      lineStyle: {
        width: 0
      },
      showSymbol: false,
      areaStyle: {
        opacity: 0.8,
        color: new graphic.LinearGradient(0, 0, 0, 1, [
          {
            offset: 0,
            color: 'rgb(255, 77, 79)'
          },
          {
            offset: 1,
            color: 'rgb(170, 30, 45)'
          }
        ])
      },
      emphasis: {
        focus: 'series'
      },
      data: store.emotionHistoryWithTime[3]
    },
    {
      name: '悲伤',
      type: 'line',
      stack: 'Total',
      smooth: 0.25,
      smoothMonotone: 'x',
      lineStyle: {
        width: 0
      },
      showSymbol: false,
      label: {
        show: false,
        position: 'top'
      },
      areaStyle: {
        opacity: 0.8,
        color: new graphic.LinearGradient(0, 0, 0, 1, [
          {
            offset: 0,
            color: 'rgb(255, 191, 0)'
          },
          {
            offset: 1,
            color: 'rgb(224, 62, 76)'
          }
        ])
      },
      emphasis: {
        focus: 'series'
      },
      data: store.emotionHistoryWithTime[4]
    }
  ]
}))
</script>

<template>
  <div id="container">
    <div id="panel">
      <div id="charts">
        <div id="chartEmotionHistory">
          <span>实时情绪变化</span>
          <v-chart id="chartHRS" :option="option" autoresize />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>

#container {
  width: 100%;
  height: 100%;
  display: flex;
  justify-content: center;
  align-items: center;
}

#panel {
  width: calc(100% - 20px);
  height: calc(100% - 20px);
  /* background: radial-gradient(circle, #100b2b, #191b68); */
  background: #100b2b;
  border-radius: 5px;
  margin: 5px;
  padding: 5px;
}

#title {
  color: rgb(255, 255, 255);
  width: 100%;
  font-size: 16px;
  height: 30px;
  /* text-align: center; */
}

#charts {
  display: flex;
  justify-content: space-around;
  height: calc(100% - 30px);
}

#charts span {
  display: block;
  color: white;
  font-size: 16px;
  height: 30px;
}

#chartEmotionHistory {
  height: calc(100% - 30px);
  width: 100%;
}
</style>
