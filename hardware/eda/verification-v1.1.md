# 小北语音机器人主板 v1.1 验收记录

日期：2026-12-05

工程：`小北语音机器人主板_20261205`

## 设计回读

- 板框：100 × 80 mm，圆角 R3
- 器件：14
- 走线：101
- 过孔：15
- 铺铜边界：4
- 实际生成铜皮：2（GND TOP、GND BOTTOM）
- `+3V3` / `+5V`：有铺铜边界，但当前实际铜岛数为 0，电源由走线连接
- 禁布区：1
- 叠层：2 层

## 最终检查

- 显式保存：`saved: true`
- 保存后重载：`status: passed`
- 重载后器件清单稳定：14 个，2 次采样一致
- 嘉立创原生 DRC：`passed: true`，`total: 0`
- I²S DATA / WS / BCLK：逐焊盘铜路径 `connected: true`
- OLED SDA：逐焊盘铜路径 `connected: true`
- OLED SCL：经过顶层跨线和 2 个过孔，逐焊盘铜路径 `connected: true`

## 制造文件 SHA-256

```text
0c10ae279d077345693ece710138a1ad6bfb6a7de9604abc161841bed6cc50b3  xiaobei-mainboard-20261205-gerber-v1.1.zip
722e94a8b36f029b8f35824c9d74b8b1f8ec2cad77b782d66821f898759b908b  xiaobei-mainboard-20261205-placement-v1.1.csv
1084beb69e3d15280eaa03be1b21b5a2e99f6309f0161b4b6d6d5c56cda2f01e  xiaobei-mainboard-20261205-final-v1.1.epro2
5a889a380c588732c69999b41f8ab10e1a6fd557a4758fe0ab270036eb914f2b  board-final-v1-1.json
453fa955ed5b464a036bed916d5411618272ea957c6b1af507cc4eb005d7ddb1  pcb-final-v1-1-top.png
eed06bcc0ab024dc977481832e72d92870748bbd6262e8ec234ac3a19168446d  pcb-final-v1-1-bottom.png
```

## 未覆盖项

- 官方 PCB 画布截图要求 EasyEDA 标签页在前台；本次工程在后台，截图 API
  明确拒绝返回陈帧。交付使用保存重载后的实际回读图与官方 Gerber 数据。
- `.epro2` 已通过 ZIP 完整性和哈希校验，但未导入为新工程做恢复演练。
- 下单前仍需核对实际采购模块的丝印针脚顺序，尤其是 MAX98357A 七针模块。
