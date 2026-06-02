#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

#include "stm32f4xx_hal.h"

void Error_Handler(void);

#define ADC_BUF_SIZE        1024
#define WAVE_TABLE_SIZE     256
#define CMD_BUF_SIZE        64

extern UART_HandleTypeDef huart1;
extern ADC_HandleTypeDef hadc1;
extern DMA_HandleTypeDef hdma_adc1;
extern TIM_HandleTypeDef htim2;
extern TIM_HandleTypeDef htim6;
extern DAC_HandleTypeDef hdac;

extern volatile uint8_t adc_capture_active;
extern volatile uint8_t wave_gen_active;
extern uint16_t adc_buf[ADC_BUF_SIZE];
extern const uint16_t wave_sine[WAVE_TABLE_SIZE];
extern uint16_t wave_triangle[WAVE_TABLE_SIZE];
extern uint16_t wave_saw[WAVE_TABLE_SIZE];
extern uint16_t wave_square[WAVE_TABLE_SIZE];

void MX_USART1_UART_Init(void);
void MX_ADC1_Init(void);
void MX_DMA_Init(void);
void MX_TIM2_Init(void);
void MX_DAC_Init(void);
void MX_TIM6_Init(void);

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
