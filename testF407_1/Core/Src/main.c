#include "main.h"
#include "gpio.h"
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <math.h>

#define UART_BAUDRATE       460800
#define ADC_REF_VOLTAGE     3300

UART_HandleTypeDef huart1;
ADC_HandleTypeDef hadc1;
DMA_HandleTypeDef hdma_adc1;
TIM_HandleTypeDef htim2;
DAC_HandleTypeDef hdac;
TIM_HandleTypeDef htim6;

volatile uint8_t adc_capture_active = 0;
volatile uint8_t wave_gen_active = 0;

uint16_t adc_buf[ADC_BUF_SIZE];
volatile uint32_t adc_dma_half_done = 0;
volatile uint32_t adc_dma_full_done = 0;

char cmd_buf[CMD_BUF_SIZE];
volatile uint8_t cmd_idx = 0;
volatile uint8_t cmd_ready = 0;

const uint16_t wave_sine[WAVE_TABLE_SIZE] = {
  2048,2098,2148,2199,2249,2299,2349,2399,
  2448,2498,2547,2595,2644,2691,2739,2786,
  2832,2878,2923,2968,3012,3055,3098,3140,
  3181,3221,3261,3300,3338,3375,3411,3446,
  3481,3514,3547,3579,3609,3639,3668,3696,
  3723,3749,3774,3798,3821,3843,3864,3883,
  3902,3920,3936,3952,3966,3980,3992,4003,
  4013,4022,4030,4037,4043,4048,4052,4054,
  4056,4056,4056,4054,4052,4048,4043,4037,
  4030,4022,4013,4003,3992,3980,3966,3952,
  3936,3920,3902,3883,3864,3843,3821,3798,
  3774,3749,3723,3696,3668,3639,3609,3579,
  3547,3514,3481,3446,3411,3375,3338,3300,
  3261,3221,3181,3140,3098,3055,3012,2968,
  2923,2878,2832,2786,2739,2691,2644,2595,
  2547,2498,2448,2399,2349,2299,2249,2199,
  2148,2098,2048,1997,1947,1897,1847,1797,
  1747,1698,1649,1600,1552,1504,1457,1410,
  1363,1318,1273,1228,1184,1140,1098,1056,
  1015,974,935,896,858,821,784,749,
  715,681,649,617,586,557,528,500,
  473,447,422,397,374,352,331,312,
  293,275,259,243,229,216,203,192,
  182,173,166,159,153,148,144,141,
  140,139,140,141,144,148,153,159,
  166,173,182,192,203,216,229,243,
  259,275,293,312,331,352,374,397,
  422,447,473,500,528,557,586,617,
  649,681,715,749,784,821,858,896,
  935,974,1015,1056,1098,1140,1184,1228,
  1273,1318,1363,1410,1457,1504,1552,1600,
  1649,1698,1747,1797,1847,1897,1947,1997
};

uint16_t wave_triangle[WAVE_TABLE_SIZE];
uint16_t wave_saw[WAVE_TABLE_SIZE];
uint16_t wave_square[WAVE_TABLE_SIZE];

static const uint16_t *wave_table = wave_sine;
static uint16_t wave_phase = 0;

void SystemClock_Config(void);

static void UART_SendString(char *str)
{
  HAL_UART_Transmit(&huart1, (uint8_t *)str, strlen(str), 100);
}

static void UART_SendBinary(uint8_t *data, uint16_t len)
{
  HAL_UART_Transmit(&huart1, data, len, 1000);
}

static void ParseCommand(void)
{
  char *cmd = cmd_buf;
  char response[64];

  if (strcmp(cmd, "*IDN?") == 0) {
    UART_SendString("F407_Oscilloscope_SigGen\r\n");
  }
  else if (strcmp(cmd, "ADC:START") == 0) {
    adc_capture_active = 1;
    HAL_TIM_Base_Start(&htim2);
    HAL_ADC_Start_DMA(&hadc1, (uint32_t *)adc_buf, ADC_BUF_SIZE);
    UART_SendString("ADC Started\r\n");
  }
  else if (strcmp(cmd, "ADC:STOP") == 0) {
    adc_capture_active = 0;
    HAL_ADC_Stop_DMA(&hadc1);
    HAL_TIM_Base_Stop(&htim2);
    UART_SendString("ADC Stopped\r\n");
  }
  else if (strncmp(cmd, "ADC:RATE ", 9) == 0) {
    uint32_t rate = atoi(cmd + 9);
    if (rate < 100) rate = 100;
    if (rate > 100000) rate = 100000;
    uint32_t tim_clk = HAL_RCC_GetPCLK1Freq() * 2;
    uint32_t arr = tim_clk / rate - 1;
    if (arr < 1) arr = 1;
    if (arr > 0xFFFF) arr = 0xFFFF;
    __HAL_TIM_SET_AUTORELOAD(&htim2, arr);
    __HAL_TIM_SET_PRESCALER(&htim2, 0);
    uint32_t actual_rate = tim_clk / (arr + 1);
    snprintf(response, sizeof(response), "ADC Rate: %lu Hz\r\n", (unsigned long)actual_rate);
    UART_SendString(response);
  }
  else if (strncmp(cmd, "DAC:SIN ", 8) == 0) {
    wave_gen_active = 1;
    wave_table = wave_sine;
    char *p1 = cmd + 8;
    char *sp = strchr(p1, ' ');
    uint32_t freq = 1000;
    uint16_t amp = 100;
    if (sp) { *sp = 0; freq = atoi(p1); amp = atoi(sp + 1); }
    else { freq = atoi(p1); }
    if (freq < 1) freq = 1;
    if (freq > 100000) freq = 100000;
    if (amp > 100) amp = 100;
    uint32_t sr = freq * WAVE_TABLE_SIZE;
    uint32_t tim_clk = HAL_RCC_GetPCLK1Freq() * 2;
    uint32_t arr = tim_clk / sr - 1;
    if (arr < 1) arr = 1;
    if (arr > 0xFFFF) arr = 0xFFFF;
    __HAL_TIM_SET_AUTORELOAD(&htim6, arr);
    __HAL_TIM_SET_COUNTER(&htim6, 0);
    HAL_DAC_SetValue(&hdac, DAC_CHANNEL_1, DAC_ALIGN_12B_R, 2048);
    HAL_TIM_Base_Start_IT(&htim6);
    HAL_DAC_Start(&hdac, DAC_CHANNEL_1);
    snprintf(response, sizeof(response), "Sine %luHz Amp=%u%%\r\n", (unsigned long)freq, amp);
    UART_SendString(response);
  }
  else if (strncmp(cmd, "DAC:SQU ", 8) == 0) {
    wave_gen_active = 1;
    wave_table = wave_square;
    char *p1 = cmd + 8;
    char *sp = strchr(p1, ' ');
    uint32_t freq = 1000;
    uint16_t amp = 100;
    if (sp) { *sp = 0; freq = atoi(p1); amp = atoi(sp + 1); }
    else { freq = atoi(p1); }
    if (freq < 1) freq = 1;
    if (freq > 100000) freq = 100000;
    if (amp > 100) amp = 100;
    uint32_t sr = freq * WAVE_TABLE_SIZE;
    uint32_t tim_clk = HAL_RCC_GetPCLK1Freq() * 2;
    uint32_t arr = tim_clk / sr - 1;
    if (arr < 1) arr = 1;
    if (arr > 0xFFFF) arr = 0xFFFF;
    __HAL_TIM_SET_AUTORELOAD(&htim6, arr);
    __HAL_TIM_SET_COUNTER(&htim6, 0);
    HAL_DAC_SetValue(&hdac, DAC_CHANNEL_1, DAC_ALIGN_12B_R, 2048);
    HAL_TIM_Base_Start_IT(&htim6);
    HAL_DAC_Start(&hdac, DAC_CHANNEL_1);
    snprintf(response, sizeof(response), "Square %luHz Amp=%u%%\r\n", (unsigned long)freq, amp);
    UART_SendString(response);
  }
  else if (strncmp(cmd, "DAC:TRI ", 8) == 0) {
    wave_gen_active = 1;
    wave_table = wave_triangle;
    char *p1 = cmd + 8;
    char *sp = strchr(p1, ' ');
    uint32_t freq = 1000;
    uint16_t amp = 100;
    if (sp) { *sp = 0; freq = atoi(p1); amp = atoi(sp + 1); }
    else { freq = atoi(p1); }
    if (freq < 1) freq = 1;
    if (freq > 100000) freq = 100000;
    if (amp > 100) amp = 100;
    uint32_t sr = freq * WAVE_TABLE_SIZE;
    uint32_t tim_clk = HAL_RCC_GetPCLK1Freq() * 2;
    uint32_t arr = tim_clk / sr - 1;
    if (arr < 1) arr = 1;
    if (arr > 0xFFFF) arr = 0xFFFF;
    __HAL_TIM_SET_AUTORELOAD(&htim6, arr);
    __HAL_TIM_SET_COUNTER(&htim6, 0);
    HAL_DAC_SetValue(&hdac, DAC_CHANNEL_1, DAC_ALIGN_12B_R, 2048);
    HAL_TIM_Base_Start_IT(&htim6);
    HAL_DAC_Start(&hdac, DAC_CHANNEL_1);
    snprintf(response, sizeof(response), "Triangle %luHz Amp=%u%%\r\n", (unsigned long)freq, amp);
    UART_SendString(response);
  }
  else if (strncmp(cmd, "DAC:SAW ", 8) == 0) {
    wave_gen_active = 1;
    wave_table = wave_saw;
    char *p1 = cmd + 8;
    char *sp = strchr(p1, ' ');
    uint32_t freq = 1000;
    uint16_t amp = 100;
    if (sp) { *sp = 0; freq = atoi(p1); amp = atoi(sp + 1); }
    else { freq = atoi(p1); }
    if (freq < 1) freq = 1;
    if (freq > 100000) freq = 100000;
    if (amp > 100) amp = 100;
    uint32_t sr = freq * WAVE_TABLE_SIZE;
    uint32_t tim_clk = HAL_RCC_GetPCLK1Freq() * 2;
    uint32_t arr = tim_clk / sr - 1;
    if (arr < 1) arr = 1;
    if (arr > 0xFFFF) arr = 0xFFFF;
    __HAL_TIM_SET_AUTORELOAD(&htim6, arr);
    __HAL_TIM_SET_COUNTER(&htim6, 0);
    HAL_DAC_SetValue(&hdac, DAC_CHANNEL_1, DAC_ALIGN_12B_R, 2048);
    HAL_TIM_Base_Start_IT(&htim6);
    HAL_DAC_Start(&hdac, DAC_CHANNEL_1);
    snprintf(response, sizeof(response), "Sawtooth %luHz Amp=%u%%\r\n", (unsigned long)freq, amp);
    UART_SendString(response);
  }
  else if (strcmp(cmd, "DAC:STOP") == 0) {
    wave_gen_active = 0;
    HAL_TIM_Base_Stop_IT(&htim6);
    HAL_DAC_Stop(&hdac, DAC_CHANNEL_1);
    UART_SendString("Generator Stopped\r\n");
  }
  else {
    UART_SendString("ERR: Unknown command\r\n");
  }
}

int main(void)
{
  HAL_Init();
  SystemClock_Config();

  for (int i = 0; i < WAVE_TABLE_SIZE; i++) {
    int v = (int)((i < WAVE_TABLE_SIZE / 2) ? (i * 4095 * 2 / WAVE_TABLE_SIZE) : (4095 * 2 - i * 4095 * 2 / WAVE_TABLE_SIZE));
    if (v > 4095) v = 4095;
    if (v < 0) v = 0;
    wave_triangle[i] = (uint16_t)v;
  }
  for (int i = 0; i < WAVE_TABLE_SIZE; i++) {
    wave_saw[i] = (uint16_t)(i * 4095 / WAVE_TABLE_SIZE);
  }
  for (int i = 0; i < WAVE_TABLE_SIZE; i++) {
    wave_square[i] = (i < WAVE_TABLE_SIZE / 2) ? 4095 : 0;
  }

  MX_GPIO_Init();
  MX_DMA_Init();
  MX_USART1_UART_Init();
  MX_ADC1_Init();
  MX_TIM2_Init();
  MX_DAC_Init();
  MX_TIM6_Init();

  __HAL_UART_ENABLE_IT(&huart1, UART_IT_RXNE);

  UART_SendString("\r\n==== F407 Oscilloscope & Signal Generator ====\r\n");
  UART_SendString("PA0=ADC Input | PA4=DAC Output\r\n");
  UART_SendString("PA9=TX PA10=RX 921600baud\r\n");
  UART_SendString("Commands: *IDN?, ADC:START/STOP, ADC:RATE <Hz>\r\n");
  UART_SendString("  DAC:SIN/SQU/TRI/SAW <freq> <amp%%>, DAC:STOP\r\n");

  while (1)
  {
    if (cmd_ready) {
      ParseCommand();
      cmd_idx = 0;
      memset(cmd_buf, 0, sizeof(cmd_buf));
      cmd_ready = 0;
    }

    if (adc_dma_half_done) {
      adc_dma_half_done = 0;
      if (adc_capture_active) {
        uint8_t hdr[4] = {0xAA, 0x55, (ADC_BUF_SIZE / 2) >> 8, (ADC_BUF_SIZE / 2) & 0xFF};
        UART_SendBinary(hdr, 4);
        uint8_t *p = (uint8_t *)adc_buf;
        UART_SendBinary(p, ADC_BUF_SIZE);
      }
    }

    if (adc_dma_full_done) {
      adc_dma_full_done = 0;
      if (adc_capture_active) {
        uint8_t hdr[4] = {0xAA, 0x55, (ADC_BUF_SIZE / 2) >> 8, (ADC_BUF_SIZE / 2) & 0xFF};
        UART_SendBinary(hdr, 4);
        uint8_t *p = (uint8_t *)(adc_buf + ADC_BUF_SIZE / 2);
        UART_SendBinary(p, ADC_BUF_SIZE);
      }
    }
  }
}

void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLM = 8;
  RCC_OscInitStruct.PLL.PLLN = 336;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = 7;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK) {
    Error_Handler();
  }

  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK
                              | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV4;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV2;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_5) != HAL_OK) {
    Error_Handler();
  }
}

void MX_USART1_UART_Init(void)
{
  huart1.Instance = USART1;
  huart1.Init.BaudRate = UART_BAUDRATE;
  huart1.Init.WordLength = UART_WORDLENGTH_8B;
  huart1.Init.StopBits = UART_STOPBITS_1;
  huart1.Init.Parity = UART_PARITY_NONE;
  huart1.Init.Mode = UART_MODE_TX_RX;
  huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart1.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart1) != HAL_OK) {
    Error_Handler();
  }
}

void MX_ADC1_Init(void)
{
  ADC_ChannelConfTypeDef sConfig = {0};

  __HAL_RCC_ADC1_CLK_ENABLE();

  hadc1.Instance = ADC1;
  hadc1.Init.ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4;
  hadc1.Init.Resolution = ADC_RESOLUTION_12B;
  hadc1.Init.ScanConvMode = DISABLE;
  hadc1.Init.ContinuousConvMode = DISABLE;
  hadc1.Init.DiscontinuousConvMode = DISABLE;
  hadc1.Init.ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_RISING;
  hadc1.Init.ExternalTrigConv = ADC_EXTERNALTRIGCONV_T2_TRGO;
  hadc1.Init.DataAlign = ADC_DATAALIGN_RIGHT;
  hadc1.Init.NbrOfConversion = 1;
  hadc1.Init.DMAContinuousRequests = ENABLE;
  hadc1.Init.EOCSelection = ADC_EOC_SINGLE_CONV;
  if (HAL_ADC_Init(&hadc1) != HAL_OK) {
    Error_Handler();
  }

  sConfig.Channel = ADC_CHANNEL_0;
  sConfig.Rank = 1;
  sConfig.SamplingTime = ADC_SAMPLETIME_15CYCLES;
  if (HAL_ADC_ConfigChannel(&hadc1, &sConfig) != HAL_OK) {
    Error_Handler();
  }
}

void MX_DMA_Init(void)
{
  __HAL_RCC_DMA2_CLK_ENABLE();

  HAL_NVIC_SetPriority(DMA2_Stream0_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(DMA2_Stream0_IRQn);
}

void MX_TIM2_Init(void)
{
  TIM_MasterConfigTypeDef sMasterConfig = {0};
  __HAL_RCC_TIM2_CLK_ENABLE();

  htim2.Instance = TIM2;
  htim2.Init.Prescaler = 0;
  htim2.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim2.Init.Period = 839;
  htim2.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim2.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_Base_Init(&htim2) != HAL_OK) {
    Error_Handler();
  }

  sMasterConfig.MasterOutputTrigger = TIM_TRGO_UPDATE;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim2, &sMasterConfig) != HAL_OK) {
    Error_Handler();
  }
}

void MX_DAC_Init(void)
{
  DAC_ChannelConfTypeDef sConfig = {0};
  __HAL_RCC_DAC_CLK_ENABLE();

  hdac.Instance = DAC;
  if (HAL_DAC_Init(&hdac) != HAL_OK) {
    Error_Handler();
  }

  sConfig.DAC_Trigger = DAC_TRIGGER_NONE;
  sConfig.DAC_OutputBuffer = DAC_OUTPUTBUFFER_ENABLE;
  if (HAL_DAC_ConfigChannel(&hdac, &sConfig, DAC_CHANNEL_1) != HAL_OK) {
    Error_Handler();
  }
}

void MX_TIM6_Init(void)
{
  __HAL_RCC_TIM6_CLK_ENABLE();

  htim6.Instance = TIM6;
  htim6.Init.Prescaler = 0;
  htim6.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim6.Init.Period = 83;
  htim6.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_Base_Init(&htim6) != HAL_OK) {
    Error_Handler();
  }

  HAL_NVIC_SetPriority(TIM6_DAC_IRQn, 1, 0);
  HAL_NVIC_EnableIRQ(TIM6_DAC_IRQn);
}



void HAL_ADC_ConvHalfCpltCallback(ADC_HandleTypeDef *hadc)
{
  if (hadc->Instance == ADC1) {
    adc_dma_half_done = 1;
  }
}

void HAL_ADC_ConvCpltCallback(ADC_HandleTypeDef *hadc)
{
  if (hadc->Instance == ADC1) {
    adc_dma_full_done = 1;
  }
}

void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
  if (htim->Instance == TIM6) {
    if (wave_gen_active && wave_table) {
      uint16_t val = wave_table[wave_phase];
      wave_phase++;
      if (wave_phase >= WAVE_TABLE_SIZE) {
        wave_phase = 0;
      }
      DAC->DHR12R1 = val;
    }
  }
}

void Error_Handler(void)
{
  __disable_irq();
  while (1) {}
}

#ifdef USE_FULL_ASSERT
void assert_failed(uint8_t *file, uint32_t line) {}
#endif
