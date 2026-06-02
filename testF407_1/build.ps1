$ErrorActionPreference = "Stop"
$GCC = "D:\arm_gnu_toolchain_15_2\bin\arm-none-eabi-gcc.exe"
$SIZE = "D:\arm_gnu_toolchain_15_2\bin\arm-none-eabi-size.exe"

$SRC_DIR = $PSScriptRoot
$BUILD_DIR = "$SRC_DIR\Debug"
$ELFTARGET = "$BUILD_DIR\testF407_1.elf"

$cFlags = @(
  "-mcpu=cortex-m4", "-std=gnu11", "-g3", "-DDEBUG", "-DUSE_HAL_DRIVER",
  "-DSTM32F407xx", "-O0", "-ffunction-sections", "-fdata-sections", "-Wall",
  "--specs=nano.specs", "-mfpu=fpv4-sp-d16", "-mfloat-abi=hard", "-mthumb", "-c"
)

$includes = @(
  "-I$SRC_DIR/Core/Inc",
  "-I$SRC_DIR/Drivers/STM32F4xx_HAL_Driver/Inc",
  "-I$SRC_DIR/Drivers/STM32F4xx_HAL_Driver/Inc/Legacy",
  "-I$SRC_DIR/Drivers/CMSIS/Device/ST/STM32F4xx/Include",
  "-I$SRC_DIR/Drivers/CMSIS/Include"
)

$ldFlags = @(
  "-mcpu=cortex-m4",
  "-T$SRC_DIR/STM32F407ZGTX_FLASH.ld",
  "--specs=nosys.specs",
  "-Wl,-Map=$BUILD_DIR/testF407_1.map",
  "-Wl,--gc-sections",
  "-static",
  "--specs=nano.specs",
  "-mfpu=fpv4-sp-d16",
  "-mfloat-abi=hard",
  "-mthumb",
  "-Wl,--start-group", "-lc", "-lm", "-Wl,--end-group"
)

[System.Collections.ArrayList]$allObjs = @()
$objlistFile = "$BUILD_DIR\objects.list"

$coreDir = "$BUILD_DIR\Core\Src"
$halDir  = "$BUILD_DIR\Drivers\STM32F4xx_HAL_Driver\Src"
$startupDir = "$BUILD_DIR\Core\Startup"

$coreSrcs = @(
  "$SRC_DIR\Core\Src\gpio.c",
  "$SRC_DIR\Core\Src\main.c",
  "$SRC_DIR\Core\Src\stm32f4xx_hal_msp.c",
  "$SRC_DIR\Core\Src\stm32f4xx_it.c",
  "$SRC_DIR\Core\Src\syscalls.c",
  "$SRC_DIR\Core\Src\sysmem.c",
  "$SRC_DIR\Core\Src\system_stm32f4xx.c"
)

$halSrcs = @(
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_adc.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_adc_ex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_cortex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_dac.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_dma.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_dma_ex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_exti.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_flash.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_flash_ex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_flash_ramfunc.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_gpio.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_pwr.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_pwr_ex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_rcc.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_rcc_ex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_tim.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_tim_ex.c",
  "$SRC_DIR\Drivers\STM32F4xx_HAL_Driver\Src\stm32f4xx_hal_uart.c"
)

$asmSrc  = "$SRC_DIR\Core\Startup\startup_stm32f407zgtx.s"
$asmObj  = "$startupDir\startup_stm32f407zgtx.o"

New-Item -ItemType Directory -Path $coreDir -Force | Out-Null
New-Item -ItemType Directory -Path $halDir -Force | Out-Null
New-Item -ItemType Directory -Path $startupDir -Force | Out-Null

function Compile-C {
  param([string]$src, [string]$outdir)
  $name = [System.IO.Path]::GetFileName($src)
  $obj  = Join-Path $outdir "$([System.IO.Path]::GetFileNameWithoutExtension($src)).o"
  [void]$allObjs.Add($obj)
  Write-Host "CC  $name" -ForegroundColor Cyan
  $gccArgs = $cFlags + $includes + @($src, "-o", $obj)
  & $GCC @gccArgs
  if ($LASTEXITCODE -ne 0) { throw "Compile FAILED: $src" }
}

Write-Host "=== Compiling Core ($($coreSrcs.Count) files) ===" -ForegroundColor Green
foreach ($s in $coreSrcs) { Compile-C $s $coreDir }

Write-Host "=== Compiling HAL ($($halSrcs.Count) files) ===" -ForegroundColor Green
foreach ($s in $halSrcs) { Compile-C $s $halDir }

Write-Host "=== Assembling startup ===" -ForegroundColor Green
[void]$allObjs.Add($asmObj)
$asmFlags = @("-mcpu=cortex-m4", "-g3", "-DDEBUG", "-c", "-x", "assembler-with-cpp",
              "--specs=nano.specs", "-mfpu=fpv4-sp-d16", "-mfloat-abi=hard", "-mthumb",
              "-o", $asmObj, $asmSrc)
& $GCC @asmFlags
if ($LASTEXITCODE -ne 0) { throw "Asm FAILED" }

Write-Host "=== Linking ($($allObjs.Count) objects) ===" -ForegroundColor Green
Set-Content -Path $objlistFile -Value $allObjs

$linkArgs = @("-o", $ELFTARGET) + $allObjs + $ldFlags
& $GCC @linkArgs
if ($LASTEXITCODE -ne 0) { throw "Link FAILED" }

Write-Host ""
Write-Host "===== BUILD SUCCESS =====" -ForegroundColor Green
& $SIZE $ELFTARGET
Write-Host "ELF: $ELFTARGET"
