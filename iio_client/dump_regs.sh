#!/usr/bin/env bash

base=$1

read() {
  reg=$(($base + $1))
  busybox devmem $reg 32
}

registers=(
  0x1c # I2C_I2C_STATUS_0
  0x44
  0x58
  0x68
  0x70
  0x80
  0x88
  0xb0
  0xb8
  0xc4
  0xd0
)


for reg in "${registers[@]}"; do
  val=$(read $reg)
  echo $reg $val
done
