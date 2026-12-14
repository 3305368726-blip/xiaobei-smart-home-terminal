# 小北无人机母座 CAD v0.1

## 目标

为 `160 × 160 × 25 mm` 的 ESP32 迷你无人机提供更大的承载和起降平台，并保留
左右双门、双舵机、门限位和母座电子仓空间。本版是概念 CAD，尚未实物打印。

## 主要尺寸

| 项目 | 尺寸 |
|---|---:|
| 外框 | 250 × 250 × 115 mm |
| 落位平台 | 205 × 205 mm |
| 平台距无人机横向总余量 | 45 mm |
| 单边横向余量 | 约 22.5 mm |
| 无人机包络 | 160 × 160 × 25 mm |
| 平台顶面高度 | 57 mm |
| 无人机包络顶面 | 82 mm |
| 关闭门底面 | 约 112 mm |
| 顶部净空 | 约 30 mm |
| 门开启角 | 100° |
| 开启装配总高 | 约 237.4 mm |

无人机、平台和 PCB 是空间包络体，不是采购件模型。舵机支架按标准尺寸数字舵机
的安装包络设计，实际购买舵机后必须重新核对孔位和舵盘高度。

## 文件

```text
mothership/
├── mothership.py       # 参数化 CAD 源文件
├── export.py           # 直接导出脚本
├── render_preview.py   # STL 姿态预览
├── STEP/               # 关闭和开启装配
├── STL/                # 装配与独立打印件
├── GLB/                # 关闭和开启装配预览
├── closed-preview.png
├── open-preview.png
└── top-preview.png
```

## 打印建议

- 材料：PETG
- 工艺：FDM
- 喷嘴：0.4 mm
- 层高：0.2 mm
- 建议打印机有效空间：至少 256 × 256 × 256 mm
- 壳体壁厚：4 mm
- 门板厚度：3 mm

壳体、平台、导向框、左右门和舵机支架已分别导出 STL。关闭/开启装配 STL 只用于
查看和切片前的装配检查，不建议把整个装配作为单一打印件。

## 已做检查

- 关闭装配包围盒为 `250 × 250 × 115 mm`。
- 开启装配包围盒约为 `294.6 × 250 × 237.4 mm`。
- 平台相对无人机每个方向多出 `45 mm`。
- 平台、导向框、舵机支架均在壳体内部包络内。
- 关闭姿态各主要实体之间无大于 `0.001 mm³` 的体积干涉。
- 开启姿态门板与壳体、舵机支架之间无大于 `0.001 mm³` 的体积干涉。
- STEP、STL 和 GLB 均已成功生成。

## 尚未验证

- 自动 FDM DFM 检查未执行：本机缺少 Trimesh 环境，网络无法安装约 40 MB 依赖。
- 尚未检查实际打印机热床附着力、翘曲、支撑和耗材收缩。
- 铰链轴、轴承、摩擦阻尼、舵盘、紧固件和线缆通道仍需按采购件细化。
- 前门 OLED、麦克风、扬声器和按键开孔尚未细化。
- 未进行承重、落震、螺旋桨气流、门体扭转和 20 次寿命测试。
- 250 mm 壳体需要确认实际打印机能够稳定打印；较小设备应进一步拆分侧板。

## 参数修改

修改 `mothership.py` 顶部的 `model.param(...)` 后重新运行导出脚本。当前环境可
使用已缓存的 build123d Python：

```powershell
& 'C:\Users\liu\.cache\cad\base\7f6d02163459b586\Scripts\python.exe' `
  hardware\mechanical\mothership\export.py
```

该命令会重新生成 STEP、STL、GLB，但目前不会自动重新生成预览图。预览图使用：

```powershell
& 'C:\Users\liu\.cache\cad\base\7f6d02163459b586\Scripts\python.exe' `
  hardware\mechanical\mothership\render_preview.py `
  hardware\mechanical\mothership\STL\mothership_enlarged_open.stl `
  hardware\mechanical\mothership\open-preview.png 24 -58
```

## CAD 内核修复记录

本机原先同时存在 cad 0.11.17 和 0.11.23，两个版本的内核环境都不完整。CAD 服务端
需要和命令行保持同一版本，否则会拒绝构建。当前已统一并验证为 0.11.23：

```powershell
cad --version
cad server start
cad run -c `
  'import build123d, cad; print(build123d.__version__, cad.__version__)'
```

验证结果：

```text
CAD_KERNEL_OK 0.13.0 0.11.23
```

`C:\Users\liu\.cache\cad\base\4530cd6021023b2d` 已使用本机已有的 build123d
依赖和 cad 0.11.23 程序组合恢复，并写入官方 `cad-env.json`。`D:\Tools\uv-bin`
中的命令行程序也已替换为 0.11.23。

原空环境及旧工具环境备份：

```text
C:\Users\liu\.cache\cad\base\ce4771dfc6b3ed4e-empty-backup-20261210
C:\Users\liu\.cache\cad\base\4530cd6021023b2d-empty-backup-20261210
D:\Tools\uv-tools\cad-0.11.17-backup-20261210
```

当前 `cad --version`、CAD 服务端和 Codex CAD 查看器均使用 0.11.23。自动升级到
0.11.24 仍可能因本机 uv TLS/网络设置失败，但不影响 0.11.23 的建模、快照和内部
查看器调用。
