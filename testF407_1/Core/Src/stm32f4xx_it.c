#include "main.h"
#include "stm32f4xx_it.h"

extern UART_HandleTypeDef huart1;
extern DMA_HandleTypeDef hdma_adc1;
extern ADC_HandleTypeDef hadc1;
extern TIM_HandleTypeDef htim6;

void NMI_Handler(void)
{
  while (1) {}
}

void HardFault_Handler(void)
{
  while (1) {}
}

void MemManage_Handler(void)
{
  while (1) {}
}

void BusFault_Handler(void)
{
  while (1) {}
}

void UsageFault_Handler(void)
{
  while (1) {}
}

void SVC_Handler(void) {}
void DebugMon_Handler(void) {}
void PendSV_Handler(void) {}

void SysTick_Handler(void)
{
  HAL_IncTick();
}

void USART1_IRQHandler(void)
{
  if (__HAL_UART_GET_FLAG(&huart1, UART_FLAG_RXNE)) {
    extern volatile uint8_t cmd_idx;
    extern volatile uint8_t cmd_ready;
    extern char cmd_buf[];
    uint8_t ch = (uint8_t)(huart1.Instance->DR & 0xFF);
    if (ch == '\r' || ch == '\n') {
      if (cmd_idx > 0) {
        cmd_buf[cmd_idx] = '\0';
        cmd_ready = 1;
        cmd_idx = 0;
      }
    } else if (cmd_idx < 63) {
      cmd_buf[cmd_idx++] = ch;
    }
    __HAL_UART_CLEAR_FLAG(&huart1, UART_FLAG_RXNE);
  }
}

void DMA2_Stream0_IRQHandler(void)
{
  HAL_DMA_IRQHandler(&hdma_adc1);
}

void ADC_IRQHandler(void)
{
  HAL_ADC_IRQHandler(&hadc1);
}

void TIM6_DAC_IRQHandler(void)
{
  HAL_TIM_IRQHandler(&htim6);
}
