#!/usr/bin/env python3

"""
  Run BMI088 via MAX9295d and MAX9296A form user space

  pip3 install smbus2
  pip3 install gpiod

  Copy blacklist-hawk-temp.conf to /etc/modprobe.d/blacklist-hawk-temp.conf
  to temporarily disable all hawk-related drivers, then reboot
  $ sudo cp blacklist-hawk-temp.conf /etc/modprobe.d/blacklist-hawk-temp.conf

  To disable webui
  $ touch /home/slamcore/.disable_watchdog
  $ sudo systemctl restart watchdogd
  $ sudo systemctl stop slamcore-webui
  $ sudo systemctl disable slamcore-webui

"""

from collections import namedtuple
from datetime import datetime
import time
import argparse

from smbus2 import SMBus, i2c_msg
import gpiod

# Configuration for BMI088 and from bmi088.c in driver sources
ACC1_IRQ_GPIO                 = 13 # line of gpiochip1 PCC.01 (AON)
GYR1_IRQ_GPIO                 = 31 # line of gpiochip1 PGG.00 (AON)
BMI_ACC_ADDR                  = 0x19
BMI_GYR_ADDR                  = 0x69
BMI_REG_ACC_CHIP_ID           = 0x00
BMI_REG_GYR_CHIP_ID           = 0x00
BMI_REG_ACC_PWR_CONF_ACTV     = 0x00
BMI_REG_ACC_PWR_CTRL_ON       = 0x04
BMI_REG_ACC_PWR_CONF          = 0x7C
BMI_REG_ACC_PWR_CTRL          = 0x7D
BMI_REG_ACC_PWR_CONF_SUSP     = 0x03
BMI_REG_ACC_PWR_CTRL_OFF      = 0x00
BMI_REG_GYR_LPM1              = 0x11
BMI_REG_GYR_LPM1_NORM         = 0x00
BMI_REG_GYR_LPM1_SUSP         = 0x80
BMI_REG_INT1_IO_CTRL          = 0x53
BMI_REG_INT_MAP_DATA          = 0x58
BMI_INT1_OUT_ACTIVE_HIGH      = 0x0A
BMI_REG_INT2_IO_CTRL          = 0x54
BMI_INT1_DTRDY                = 0x04
BMI_REG_GYR_INT_CTRL          = 0x15
BMI_REG_GYR_INT_CTRL_DIS      = 0x00
BMI_REG_INT_3_4_IO_CONF       = 0x16
BMI_REG_INT_3_ACTIVE_HIGH     = 0x01
BMI_REG_INT_3_4_IO_MAP        = 0x18
BMI_REG_INT_3_4_IO_MAP_INT3   = 0x01
BMI_REG_GYR_INT_CTRL_DATA_EN  = 0x80
BMI_REG_ACC_DATA              = 0x12
BMI_REG_GYR_DATA              = 0x02
BMI_REG_ACC_CONF              = 0x40
BMI_REG_GYR_BW                = 0x10
BMI_REG_INTX_IO_CTRL_OUT_EN   = 0x08
BMI_REG_INTX_IO_CTRL_ACTV_HI  = 0x02
BMI_REG_INT_3_4_IO_CONF_3_HI  = 0x01
BMI_REG_INT_3_4_IO_CONF_4_HI  = 0x04
BMI_REG_ACC_SOFTRESET         = 0x7E
BMI_REG_ACC_SOFTRESET_EXE     = 0xB6
BMI_REG_GYR_SOFTRESET         = 0x14
BMI_REG_GYR_SOFTRESET_EXE     = 0xB6
BMI_GYR_PM_DELAY_MS           = 30
BMI_ACC_PM_DELAY_MS           = 5
BMI_ACC_SOFTRESET_DELAY_MS    = 50
BMI_GYR_SOFTRESET_DELAY_MS    = 50
BMI_HW_DELAY_POR_MS           = 10
# Hardcode frequency to 100Hz and don't care about scale
# Set register to 0x0A for 400Hz
BMI_ACC_RATE_100HZ            = 0x08
BMI_REG_ACC_CONF_BWP_POR      = 0xA0
# Hardcode frequency to 100Hz and don't care about scale
# Set register to 0x03 for 400Hz
BMI_GYR_RATE_100HZ            = 0x07 # 100Hz ODR with 32Hz filter bandwidth

bmi088_edge = namedtuple('bmi088_edge', 'edge edge_event')

def get_acc_edge():
  int_io_conf = BMI_INT1_OUT_ACTIVE_HIGH if (BMI_INT1_OUT_ACTIVE_HIGH & BMI_REG_INTX_IO_CTRL_OUT_EN) > 0 else 0x00
  if (int_io_conf & BMI_REG_INTX_IO_CTRL_ACTV_HI) > 0:
    return bmi088_edge(gpiod.line.Edge.RISING, gpiod.EdgeEvent.Type.RISING_EDGE)
  return bmi088_edge(gpiod.line.Edge.FALLING, gpiod.EdgeEvent.Type.FALLING_EDGE)

def get_gyr_edge():
  if (BMI_REG_INT_3_4_IO_MAP_INT3 & BMI_REG_INT_3_4_IO_MAP_INT3) > 0:
    if (BMI_REG_INT_3_ACTIVE_HIGH & BMI_REG_INT_3_4_IO_CONF_3_HI) > 0:
      return bmi088_edge(gpiod.line.Edge.RISING,gpiod.EdgeEvent.Type.RISING_EDGE)
    return bmi088_edge(gpiod.line.Edge.FALLING,gpiod.EdgeEvent.Type.FALLING_EDGE)
  if (BMI_REG_INT_3_ACTIVE_HIGH & BMI_REG_INT_3_4_IO_CONF_4_HI) > 0:
    return bmi088_edge(gpiod.line.Edge.RISING,gpiod.EdgeEvent.Type.RISING_EDGE)
  return bmi088_edge(gpiod.line.Edge.FALLING,gpiod.EdgeEvent.Type.FALLING_EDGE)

max929x_reg = namedtuple('max929x_reg', 'address register value')

# Configuration tables for MAX9296A and MAX9295d from max929x.h in driver sources
MAX_DESER_ADDR        = 0x48
MAX_SER_DEFAULT_ADDR  = 0x40
MAX_SER_LINKA_ADDR    = 0x42
MAX_SER_LINKB_ADDR    = 0x44
MAX_DELAY_MARKER      = 0x00
MAX_PWR_GPIO          = 49 # line of gpiochip0 PH.06

max929x_deser_init = [
  max929x_reg(MAX_DESER_ADDR,       0x0010, 0x31), # Apply Reset Oneshot for changes
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  max929x_reg(MAX_DESER_ADDR,       0x0001, 0x02), # 6Gpbs
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
]
max929x_i2c_config = [
  # max929x_reg(MAX_DESER_ADDR,       0x0040, 0x16), # fast
  max929x_reg(MAX_DESER_ADDR,       0x0040, 0x26), # standard
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  # max929x_reg(MAX_DESER_ADDR,       0x0041, 0x56), # fast
  max929x_reg(MAX_DESER_ADDR,       0x0041, 0x26), # standard
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  max929x_reg(MAX_DESER_ADDR,       0x004C, 0x26),
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  max929x_reg(MAX_DESER_ADDR,       0x004D, 0x26),
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
]
max929x_en_linkA = [
  max929x_reg(MAX_DESER_ADDR,       0x0010, 0x21),   # Enable only Link A, one-shot reset
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
]
max929x_set_addr_linkA = [
  max929x_reg(MAX_SER_DEFAULT_ADDR, 0x0000, 0x84),   # Change device address of ser on Link A
]
max929x_cfg_linkA = [
  # i2c config
  # max929x_reg(MAX_SER_LINKA_ADDR, 0x0040, 0x16), # fast
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0040, 0x26), # standard
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  # max929x_reg(MAX_SER_LINKA_ADDR, 0x0041, 0x56), # fast
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0041, 0x26), # standard
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  max929x_reg(MAX_SER_LINKA_ADDR,   0x004C, 0x26),
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),
  max929x_reg(MAX_SER_LINKA_ADDR,   0x004D, 0x26),
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0xC8),

  max929x_reg(MAX_SER_LINKA_ADDR,   0x007B, 0x10),   # Change GMSL2 packet headers: Info
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0083, 0x10),   # Change GMSL2 packet headers: SPI
  max929x_reg(MAX_SER_LINKA_ADDR,   0x008B, 0x10),   # Change GMSL2 packet headers: I2C Main
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0093, 0x10),   # Change GMSL2 packet headers: GPIO
  max929x_reg(MAX_SER_LINKA_ADDR,   0x00A3, 0x10),   # Change GMSL2 packet headers: I2C1  PT
  max929x_reg(MAX_SER_LINKA_ADDR,   0x00AB, 0x10),   # Change GMSL2 packet headers: I2C2  PT
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x64),
]
max929x_cfg_pipes_linkA = [
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0002, 0x33),   # MAX9295 link A: Enable pipes X, Y
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0313, 0x03),   # MAX9295 link A: Double 10-bit data in pipes X, Y
  max929x_reg(MAX_SER_LINKA_ADDR,   0x031C, 0x34),   # MAX9295 link A: BPP = 20 in pipe X
  max929x_reg(MAX_SER_LINKA_ADDR,   0x031D, 0x34),   # MAX9295 link A: BPP = 20 in pipe X
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0308, 0x7E),   # MAX9295 link A: Port A clock to pipe X, port B clock to pipe Y
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0311, 0x21),   # MAX9295 link A: Port A data to pipe X, port B data to pipe Y
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0314, 0x6B),   # MAX9295 link A: RAW10 to pipe X
  max929x_reg(MAX_SER_LINKA_ADDR,   0x0316, 0x6B),   # MAX9295 link A: RAW10 to pipe Y
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D4, 0x20),   # Output is push-pull, no pull-up/down
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D3, 0x00),   # Drive output low (AR0234 disabled)
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x0A),
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D3, 0x10),   # Drive output high (AR0234 enabled)
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x0A),
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D7, 0x20),   # Output is push-pull, no pull-up/down
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D6, 0x00),   # Drive output low (AR0234 disabled)
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x0A),
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D6, 0x10),   # Drive output high (AR0234 enabled)
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x0A),
]
max929x_cfg_deser = [
  max929x_reg(MAX_DESER_ADDR,       0x0002, 0xF3),   # Enable all pipes
  max929x_reg(MAX_DESER_ADDR,       0x0473, 0x04),   # Un-double 10-bit data in controller 1
  max929x_reg(MAX_DESER_ADDR,       0x04B3, 0x04),   # Un-double 10-bit data in controller 2
  max929x_reg(MAX_DESER_ADDR,       0x0330, 0x04),   # Enable 2x4-lane mode
  max929x_reg(MAX_DESER_ADDR,       0x0333, 0x4E),   # Default 4-lane map on port A
  max929x_reg(MAX_DESER_ADDR,       0x0334, 0xE4),   # Default 4-lane map on port B
  max929x_reg(MAX_DESER_ADDR,       0x0320, 0x2F),   # 1500 Mbps/lane on port A
  max929x_reg(MAX_DESER_ADDR,       0x0323, 0x2F),   # 1500 Mbps/lane on port B
  max929x_reg(MAX_DESER_ADDR,       0x044A, 0xD0),   # 4 lanes on port A
  max929x_reg(MAX_DESER_ADDR,       0x048A, 0xD0),   # 4 lanes on port A
  max929x_reg(MAX_DESER_ADDR,       0x040B, 0x07),   # Pipe X: Enable 3 mappings
  max929x_reg(MAX_DESER_ADDR,       0x042D, 0x15),   # Pipe X: Map to ctrl 1
  max929x_reg(MAX_DESER_ADDR,       0x040D, 0x2B),   # Pipe X: Src is RAW10, VC0
  max929x_reg(MAX_DESER_ADDR,       0x040E, 0x2B),   # Pipe X: Dst is RAW10, VC0
  max929x_reg(MAX_DESER_ADDR,       0x040F, 0x00),   # Pipe X: Src is FS,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0410, 0x00),   # Pipe X: Dst is FS,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0411, 0x01),   # Pipe X: Src is FE,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0412, 0x01),   # Pipe X: Dst is FE,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x044B, 0x07),   # Pipe Y: Enable 3 mappings
  max929x_reg(MAX_DESER_ADDR,       0x046D, 0x15),   # Pipe Y: Map to ctrl 1
  max929x_reg(MAX_DESER_ADDR,       0x044D, 0x2B),   # Pipe Y: Src is RAW10, VC0
  max929x_reg(MAX_DESER_ADDR,       0x044E, 0x6B),   # Pipe Y: Dst is RAW10, VC1
  max929x_reg(MAX_DESER_ADDR,       0x044F, 0x00),   # Pipe Y: Src is FS,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0450, 0x40),   # Pipe Y: Dst is FS,    VC1
  max929x_reg(MAX_DESER_ADDR,       0x0451, 0x01),   # Pipe Y: Src is FE,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0452, 0x41),   # Pipe Y: Dst is FE,    VC1
  max929x_reg(MAX_DESER_ADDR,       0x048B, 0x07),   # Pipe Z: Enable 3 mappings
  max929x_reg(MAX_DESER_ADDR,       0x04AD, 0x2A),   # Pipe Z: Map to ctrl 2
  max929x_reg(MAX_DESER_ADDR,       0x048D, 0x2B),   # Pipe Z: Src is RAW10, VC0
  max929x_reg(MAX_DESER_ADDR,       0x048E, 0x2B),   # Pipe Z: Dst is RAW10, VC0
  max929x_reg(MAX_DESER_ADDR,       0x048F, 0x00),   # Pipe Z: Src is FS,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0490, 0x00),   # Pipe Z: Dst is FS,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0491, 0x01),   # Pipe Z: Src is FE,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x0492, 0x01),   # Pipe Z: Dst is FE,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x04CB, 0x07),   # Pipe U: Enable 3 mappings
  max929x_reg(MAX_DESER_ADDR,       0x04ED, 0x2A),   # Pipe U: Map to ctrl 2
  max929x_reg(MAX_DESER_ADDR,       0x04CD, 0x2B),   # Pipe U: Src is RAW10, VC0
  max929x_reg(MAX_DESER_ADDR,       0x04CE, 0x6B),   # Pipe U: Dst is RAW10, VC1
  max929x_reg(MAX_DESER_ADDR,       0x04CF, 0x00),   # Pipe U: Src is FS,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x04D0, 0x40),   # Pipe U: Dst is FS,    VC1
  max929x_reg(MAX_DESER_ADDR,       0x04D1, 0x01),   # Pipe U: Src is FE,    VC0
  max929x_reg(MAX_DESER_ADDR,       0x04D2, 0x41),   # Pipe U: Dst is FE,    VC1
]
max929x_cfg_imu_out_linkA = [
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02be, 0x03),   # INT 1 to gpio0
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02bf, 0x01),   # TX 1
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02C4, 0x03),   # INT 3 to gpio2
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02c5, 0x02),   # TX 2
]
max929x_cfg_imu_in_linkA = [
  max929x_reg(MAX_DESER_ADDR,       0x02B0, 0x84),   # gpio0
  max929x_reg(MAX_DESER_ADDR,       0x02B2, 0x01),   # RX 01
  max929x_reg(MAX_DESER_ADDR,       0x02B3, 0x84),   # gpio1
  max929x_reg(MAX_DESER_ADDR,       0x02B5, 0x02),   # RX 02
]
max929x_cfg_finalize = [
  max929x_reg(MAX_DESER_ADDR,       0x0003, 0x00),   # Disable UART1 and port swap
  max929x_reg(MAX_DESER_ADDR,       0x0001, 0x82),   # Enable I2C2
  # bit 7 set means:
  # enable pass-through I2C Channel 2 (SDA2/ RX2, SCL2/TX2) MFP5/MFP6
  # which is for the second camera... but we enable it all the time?
  max929x_reg(MAX_DESER_ADDR,       0x0005, 0x20),   # errb output disable
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x64),
]
max929x_cfg_frame_sync_pre = [
  max929x_reg(MAX_DESER_ADDR,       0x03EF, 0xC0),   # AUTO_FS_LINKS = 0, FS_USE_XTAL = 1, FS_LINK_[3:0] = 0
  max929x_reg(MAX_DESER_ADDR,       0x03E2, 0x00),   # Turn off auto master link selection
  max929x_reg(MAX_DELAY_MARKER,     0x0000, 0x78),
  max929x_reg(MAX_DESER_ADDR,       0x03EA, 0x00),   # OVLP window = 0
  max929x_reg(MAX_DESER_ADDR,       0x03EB, 0x00),
  max929x_reg(MAX_DESER_ADDR,       0x0005, 0x00),   # need disable pixel clk out in order to use MFP1
  max929x_reg(MAX_DESER_ADDR,       0x03E5, 0x35),   # 30Hz FSYNC
  max929x_reg(MAX_DESER_ADDR,       0x03E6, 0xB7),
  max929x_reg(MAX_DESER_ADDR,       0x03E7, 0x0C),
]
max929x_cfg_frame_sync_linkA = [
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02D9, 0x84),   # Enable RX on Ser MFP9
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02DB, 0x08),   # MFP8 receive id 8
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02DC, 0x84),   # Enable RX on Ser MFP10
  max929x_reg(MAX_SER_LINKA_ADDR,   0x02DE, 0x08),   # MFP8 receive id 8
]
max929x_cfg_frame_sync_post = [
  max929x_reg(MAX_DESER_ADDR,       0x03F1, 0x40),   # FSYNC TX ID [7:3] is 8
  max929x_reg(MAX_DESER_ADDR,       0x03E0, 0x00),   # Enable manual frame sync
]

def read_i2c_reg16(bus, addr, reg, len=1):
  hi = (reg >> 8) & 0xFF
  lo = reg & 0xFF
  write = i2c_msg.write(addr, [hi, lo])
  read  = i2c_msg.read(addr, len)
  bus.i2c_rdwr(write, read)
  return bytes(read)

def write_i2c_reg16(bus, addr, reg, val):
  hi = (reg >> 8) & 0xFF
  lo = reg & 0xFF
  write = i2c_msg.write(addr, [hi, lo, val])
  bus.i2c_rdwr(write)

def read_i2c_reg8(bus, addr, reg, len=1):
  write = i2c_msg.write(addr, [reg])
  read  = i2c_msg.read(addr, len)
  bus.i2c_rdwr(write, read)
  return bytes(read)

def write_i2c_reg8(bus, addr, reg, val):
  write = i2c_msg.write(addr, [reg, val])
  bus.i2c_rdwr(write)

def apply_register_table(bus, table: list[max929x_reg]):
  for reg in table:
    if reg.address == MAX_DELAY_MARKER:
      time.sleep(float(reg.value)/1000.0)
    else:
      write_i2c_reg16(bus, reg.address, reg.register, reg.value)

def main():
  parser = argparse.ArgumentParser(description="")
  parser.add_argument('-c', '--continue-on-error', action='store_true', help="Continue reading after i2c read error")
  args = parser.parse_args()

  # MAX9296A hard reset
  gpio0 = gpiod.Chip("/dev/gpiochip0")
  max_pwr_pin = gpio0.request_lines({MAX_PWR_GPIO:gpiod.LineSettings(direction=gpiod.line.Direction.OUTPUT,)})
  max_pwr_pin.set_value(MAX_PWR_GPIO, gpiod.line.Value.ACTIVE)
  time.sleep(0.1)
  max_pwr_pin.set_value(MAX_PWR_GPIO, gpiod.line.Value.INACTIVE)
  time.sleep(0.1)
  max_pwr_pin.set_value(MAX_PWR_GPIO, gpiod.line.Value.ACTIVE)
  time.sleep(0.2)

  with SMBus(bus=2) as bus:
    # Read some MAX9296 info
    val = read_i2c_reg16(bus, MAX_DESER_ADDR, 0x00)
    print(f"MAX9296A DEV_ADDR: 0x{int(val[0] >> 1):02X}")
    print(f"MAX9296A CFG_BLOCK: 0x{int(val[0] & 0x01):02X}")
    val = read_i2c_reg16(bus, MAX_DESER_ADDR, 0x0D)
    print(f"MAX9296A DEV_ID: 0x{int(val[0]):02X}")
    val = read_i2c_reg16(bus, MAX_DESER_ADDR, 0x0E)
    print(f"MAX9296A DEV_REV: 0x{int(val[0] & 0x0F):02X}")
    val = read_i2c_reg16(bus, MAX_DESER_ADDR, 0x0006)
    print(f"MAX9296A I2CSEL: 0x{int((val[0] & 0x10) >> 4):02X}")

    # Configure MAX9296A
    apply_register_table(bus, max929x_deser_init)
    apply_register_table(bus, max929x_i2c_config)
    apply_register_table(bus, max929x_en_linkA)
    try:
      apply_register_table(bus, max929x_set_addr_linkA)
    except OSError:
      print("MAX9295d address already set to 0x42")
    apply_register_table(bus, max929x_cfg_linkA)
    apply_register_table(bus, max929x_cfg_pipes_linkA)
    apply_register_table(bus, max929x_cfg_deser)
    apply_register_table(bus, max929x_cfg_imu_out_linkA)
    apply_register_table(bus, max929x_cfg_imu_in_linkA)
    apply_register_table(bus, max929x_cfg_finalize)
    apply_register_table(bus, max929x_cfg_frame_sync_pre)
    apply_register_table(bus, max929x_cfg_frame_sync_linkA)
    apply_register_table(bus, max929x_cfg_frame_sync_post)

    # Read some BMI088 info
    val = read_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_CHIP_ID)
    print(f"BMI088 ACC_CHIP_ID: 0x{int(val[0]):02X}")
    val = read_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_CHIP_ID)
    print(f"BMI088 GYR_CHIP_ID: 0x{int(val[0]):02X}")

    # Not really needed for this experiment
    acc_hw_en = False
    gyr_hw_en = False
    acc_enabled = False
    gyr_enabled = False

    # Soft-reset BMI088 accelerometer
    write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_SOFTRESET, BMI_REG_ACC_SOFTRESET_EXE)
    time.sleep(BMI_ACC_SOFTRESET_DELAY_MS/1000.0)
    acc_hw_en = False
    acc_enabled = False

    # Soft-reset BMI088 gyroscope
    write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_SOFTRESET, BMI_REG_GYR_SOFTRESET_EXE)
    time.sleep(BMI_GYR_SOFTRESET_DELAY_MS/1000.0)
    gyr_hw_en = False
    gyr_enabled = False

    # Configure GPIO data interrupts for BMI088
    acc_edge = get_acc_edge()
    gyr_edge = get_gyr_edge()
    gpio1 = gpiod.Chip("/dev/gpiochip1") # AON
    imu_gpio_pins = gpio1.request_lines({
      ACC1_IRQ_GPIO: gpiod.LineSettings(
        direction=gpiod.line.Direction.INPUT,
        edge_detection=acc_edge.edge),
      GYR1_IRQ_GPIO: gpiod.LineSettings(
        direction=gpiod.line.Direction.INPUT,
        edge_detection=gyr_edge.edge),
    })

    next_stats = time.monotonic() + 2.0
    acc_sample_count = 0
    gyr_sample_count = 0
    acc_total_reads = 0
    gyr_total_reads = 0
    acc_error_reads = 0
    gyr_error_reads = 0
    acc_prev_t_ns = 0
    gyr_prev_t_ns = 0
    acc_dt_ns = 0
    gyr_dt_ns = 0

    try:
      # Enable BMI088 accelerometer
      # first time power on, wait for power on reset time
      if not acc_hw_en:
        time.sleep(BMI_HW_DELAY_POR_MS/1000.0)
      acc_hw_en = True
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_PWR_CONF, BMI_REG_ACC_PWR_CONF_ACTV)
      time.sleep(BMI_ACC_PM_DELAY_MS/1000.0)
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_PWR_CTRL, BMI_REG_ACC_PWR_CTRL_ON)
      time.sleep(BMI_ACC_PM_DELAY_MS/1000.0)
      # TODO handle fails
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_CONF, BMI_ACC_RATE_100HZ | BMI_REG_ACC_CONF_BWP_POR)
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_INT1_IO_CTRL, BMI_INT1_OUT_ACTIVE_HIGH)
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_INT2_IO_CTRL, 0x00) # INT 1 DATA READY interrupt
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_INT_MAP_DATA, BMI_INT1_DTRDY) # INT 1 DATA READY interrupt
      acc_enabled = True
      # TODO handle fails

      # Enable BMI088 gyroscope
      # first time power on, wait for power on reset time
      if not gyr_hw_en:
        time.sleep(BMI_HW_DELAY_POR_MS/1000.0)
      gyr_hw_en = True
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_LPM1, BMI_REG_GYR_LPM1_NORM)
      # TODO handle fails
      time.sleep(BMI_GYR_PM_DELAY_MS/1000.0)
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_BW, BMI_GYR_RATE_100HZ)
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_INT_3_4_IO_CONF, BMI_REG_INT_3_ACTIVE_HIGH)
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_INT_3_4_IO_MAP, BMI_REG_INT_3_4_IO_MAP_INT3)
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_INT_CTRL, BMI_REG_GYR_INT_CTRL_DATA_EN)
      gyr_enabled = True
      # TODO handle fails

      t_beg = datetime.now()
      while True:
        if imu_gpio_pins.wait_edge_events(1.0):
          evts = imu_gpio_pins.read_edge_events(2)
          for evt in evts:
            if evt.line_offset == ACC1_IRQ_GPIO and evt.event_type == acc_edge.edge_event:
              try:
                acc_total_reads += 1
                val = read_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_DATA, 6)
                acc_sample_count += 1
                acc_dt_ns = evt.timestamp_ns - acc_prev_t_ns
                acc_prev_t_ns = evt.timestamp_ns
              except Exception as e:
                acc_error_reads += 1
                print(f"accelerometer i2c read failed: {e}")
                if not args.continue_on_error:
                  raise e
            elif evt.line_offset == GYR1_IRQ_GPIO and evt.event_type == gyr_edge.edge_event:
              try:
                gyr_total_reads += 1
                val = read_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_DATA, 6)
                gyr_sample_count += 1
                gyr_dt_ns = evt.timestamp_ns - gyr_prev_t_ns
                gyr_prev_t_ns = evt.timestamp_ns
              except Exception as e:
                gyr_error_reads += 1
                print(f"gyroscope i2c read failed: {e}")
                if not args.continue_on_error:
                  raise e
            else:
              print(f"Unexpected GPIO event {evt}")
        else:
          print(f"GPIO event wait timeout")

        now = time.monotonic()
        if now >= next_stats:
            print(f"{datetime.now()} (uptime {datetime.now() - t_beg})")
            if acc_sample_count > 0:
              print(f"acc: {acc_sample_count} {acc_dt_ns*1.0e-6:.1f}ms ({1.0e9/acc_dt_ns:.1f}Hz)")
            if gyr_sample_count > 0:
              print(f"gyr: {gyr_sample_count} {gyr_dt_ns*1.0e-6:.1f}ms ({1.0e9/gyr_dt_ns:.1f}Hz)")
            if acc_error_reads > 0 or gyr_error_reads > 0:
              print(f"i2c read errors: {acc_error_reads}/{acc_total_reads} acc, {gyr_error_reads}/{gyr_total_reads} gyr")
            next_stats = now + 2.0

    except KeyboardInterrupt as e:
      pass
    except Exception as e:
      print(e)
    finally:
      # Disable BMI088 gyroscope
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_INT_CTRL, BMI_REG_GYR_INT_CTRL_DIS)
      gyr_hw_en = False
      write_i2c_reg8(bus, BMI_GYR_ADDR, BMI_REG_GYR_LPM1, BMI_REG_GYR_LPM1_SUSP)
      # TODO handle fails
      time.sleep(BMI_GYR_PM_DELAY_MS/1000.0)
      gyr_enabled = False

      # Disable BMI088 accelerometer
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_INT_MAP_DATA, 0x0)
      acc_hw_en = False
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_PWR_CONF, BMI_REG_ACC_PWR_CONF_SUSP)
      time.sleep(BMI_ACC_PM_DELAY_MS/1000.0)
      write_i2c_reg8(bus, BMI_ACC_ADDR, BMI_REG_ACC_PWR_CTRL, BMI_REG_ACC_PWR_CTRL_OFF)
      time.sleep(BMI_ACC_PM_DELAY_MS/1000.0)
      # TODO handle fails
      acc_enabled = False

    gpio1.close()

  gpio0.close()

if __name__ == "__main__":
  main()