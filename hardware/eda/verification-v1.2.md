# 小北语音机器人主板 v1.2 验收记录

日期：2026-12-05

工程：`小北语音机器人主板_20261205`

## 本次修正

- 顶层铺铜优先级改为 `+5V=0`、`+3V3=1`、`GND=2`。
- 底层 GND 铺铜保持整板覆盖。
- 重新生成后，4 个铺铜边界均生成实际铜皮，不再只有空边框。

## 最终铺铜回读

| 网络 | 层 | 优先级 | 实际铜皮数量 |
|---|---|---:|---:|
| `+5V` | TOP | 0 | 1 |
| `+3V3` | TOP | 1 | 1 |
| `GND` | TOP | 2 | 1 |
| `GND` | BOTTOM | 0 | 1 |

## 电气检查

- 铺铜重建：4/4
- 显式保存：`saved: true`
- 保存后重载：`status: passed`
- 重载后器件清单稳定：14 个，2 次采样一致
- 嘉立创原生 DRC：`passed: true`，`total: 0`
- I²S DATA / WS / BCLK：逐焊盘铜路径 `connected: true`
- OLED SDA：逐焊盘铜路径 `connected: true`
- OLED SCL：经过顶层跨线和 2 个过孔，逐焊盘铜路径 `connected: true`

## 制造文件 SHA-256

```text
5858d835321dd1a275000539038ef0fbac52b630e75ad387049b7ab8808f2f4e  xiaobei-mainboard-20261205-gerber-v1.2.zip
722e94a8b36f029b8f35824c9d74b8b1f8ec2cad77b782d66821f898759b908b  xiaobei-mainboard-20261205-placement-v1.2.csv
c20a3c7ce8639ea099d3f865e18198a47995651af95f19ce09ee4b910cdc5400  xiaobei-mainboard-20261205-final-v1.2.epro2
fdf5191052a0e297c5258e28b3353b72a8f8125fef544008766f49a2f6cce545  board-final-v1-2.json
d73bca533a372fe8654b26f855f7d77030b845c3957858089c20b892691b106b  pcb-final-v1-2-top.png
10d5c1d10ae4ed8376c7672be0320963d1dcee25a52518fe93810df0fde21cf9  pcb-final-v1-2-bottom.png
e4360c7fd49e0cd12e2bafa99b6bf1f048296b64328c987f681d52af8be9b4cb  pcb-final-v1-2-official.png
```

## 未覆盖项

- `.epro2` 已通过 ZIP 完整性和哈希校验，但未导入为新工程做恢复演练。
- 下单前仍需核对实际采购模块的丝印针脚顺序，尤其是 MAX98357A 七针模块。
