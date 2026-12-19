# 小鱼回答屏幕显示 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增中文回答屏幕页，普通对话自动显示回答并在播放结束 30 秒后返回普通页面，同时支持语音切换数据页、表情页和回答页。

**Architecture:** 云端负责中文排版、分页和 1-bit 位图编码，固件只保存和绘制位图。固件新增一个独立的回答位图存储模块和一个屏幕模式状态层，保留现有数据页和表情页。

**Tech Stack:** FastAPI、Python 3.11、Pillow、Noto Sans CJK、WebSocket JSON、ESP-IDF、FreeRTOS、ST7735S 128×160 TFT。

**Spec:** `docs/superpowers/specs/2026-12-14-answer-screen-modes-design.md`

## Global Constraints

- 不删除 `firmware/main/display.c` 中原有 `render_frame`、`draw_open_eye`、`draw_arc` 和全部表情分支。
- 屏幕尺寸固定为 128×160，回答位图固定为 128×136、1-bit、2176 字节。
- 单条 WebSocket 文本消息不得超过现有 4096 字节缓冲区。
- 普通回答自动返回时间为播放结束后 30000 ms；手动语音模式不自动返回。
- 日志不得记录回答全文、音频、设备 Token、MQTT 密码或 API Key。
- 版本号从 `0.9.7` 升到 `0.9.8`，完成 README、固件说明和接线说明的参数同步。
- 开始修改前先把当前未提交的音乐功能验证并单独提交，避免把音乐改动混入回答屏幕提交。

---

### Task 1: 云端中文位图渲染

**Files:**
- Create: `server/app/display_render.py`
- Create: `server/tests/test_display_render.py`
- Modify: `server/app/config.py`
- Modify: `server/pyproject.toml`
- Modify: `server/uv.lock`

**Interfaces:**
- Consumes: 回答 UTF-8 文本、字体路径、最大页数。
- Produces: `render_answer_pages(text: str, *, font_path: Path, max_pages: int = 4) -> list[DisplayPage]`；`DisplayPage` 包含 `index`、`count`、`width`、`height`、`pixels: bytes`。

- [ ] **Step 1: 写失败测试**

在 `server/tests/test_display_render.py` 验证：

```python
def test_render_answer_pages_uses_fixed_bitmap_size(font_path):
    pages = render_answer_pages("无锡今天多云。", font_path=font_path)
    assert pages
    assert pages[0].width == 128
    assert pages[0].height == 136
    assert len(pages[0].pixels) == 128 * 136 // 8
    assert pages[0].count == len(pages)

def test_render_answer_pages_paginates_long_chinese(font_path):
    pages = render_answer_pages("这是用于验证自动分页的长回答。" * 12, font_path=font_path)
    assert 1 < len(pages) <= 4
    assert all(len(page.pixels) == 2176 for page in pages)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `server\.venv\Scripts\python.exe -m pytest server\tests\test_display_render.py -v`

Expected: FAIL，提示无法导入 `app.display_render`。

- [ ] **Step 3: 实现渲染器**

在 `server/app/display_render.py` 定义不可变 `DisplayPage`，使用 Pillow 的 `ImageFont.truetype` 打开字体，按 12 px 字号、4 px 左右边距、3 px 行距逐字测量并换行，最多生成 4 页。每页创建 `Image.new("1", (128, 136), 0)`，按行转换成 `row-major, MSB-first` 的 2176 字节 `bytes`。超过 4 页时在第 4 页末尾显示省略号。

在 `server/app/config.py` 增加：

```python
display_font_path: str = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
display_max_pages: int = 4
```

在 `server/pyproject.toml` 增加 Pillow 依赖并更新锁文件。

- [ ] **Step 4: 运行渲染器测试**

Run: `server\.venv\Scripts\python.exe -m pytest server\tests\test_display_render.py -v`

Expected: PASS；同时断言 Base64 后的单页 JSON 不超过 3900 字节。

- [ ] **Step 5: 提交本任务**

```powershell
git add server/app/display_render.py server/tests/test_display_render.py server/app/config.py server/pyproject.toml server/uv.lock
git commit -m "feat: render Chinese answers for TFT pages"
```

### Task 2: 云端屏幕指令与 WebSocket 事件

**Files:**
- Create: `server/app/display_commands.py`
- Create: `server/tests/test_display_commands.py`
- Modify: `server/app/conversation.py`
- Modify: `server/app/main.py`
- Modify: `server/tests/test_conversation.py`
- Modify: `server/tests/test_websocket.py`

**Interfaces:**
- Consumes: ASR 文本、会话回答、`render_answer_pages`。
- Produces: `DisplayCommandOutcome(mode, text)`、`ConversationAnswer.display_action`、`ConversationAnswer.show_answer`。

- [ ] **Step 1: 写指令测试**

测试三类指令和冲突保护：

```python
@pytest.mark.parametrize(
    ("text", "mode"),
    [
        ("切换到数据模式", "data"),
        ("显示数据页", "data"),
        ("显示表情", "face"),
        ("切到表情模式", "face"),
        ("显示刚才的回答", "answer"),
        ("切换到回答模式", "answer"),
    ],
)
def test_display_command_modes(text, mode):
    outcome = DisplayCommandHandler().handle(text)
    assert outcome is not None
    assert outcome.mode == mode

def test_temperature_query_is_not_display_command():
    assert DisplayCommandHandler().handle("无锡现在温度多少") is None
    assert DisplayCommandHandler().handle("显示温度") is None
```

- [ ] **Step 2: 运行测试确认失败**

Run: `server\.venv\Scripts\python.exe -m pytest server\tests\test_display_commands.py -v`

Expected: FAIL，模块尚不存在。

- [ ] **Step 3: 实现确定性的屏幕指令处理**

在 `DisplayCommandHandler.handle()` 中先去掉空白和标点，再用独立正则匹配数据、表情、回答三类屏幕指令。命中后返回简短中文确认语和 `mode`。在 `Conversation.answer()` 中，将其放在音乐指令之后、家庭设备指令之前，并返回：

```python
ConversationAnswer(
    text=outcome.text,
    history=self._with_history(...).history,
    display_action=outcome.mode,
    show_answer=False,
)
```

普通回答保持 `show_answer=True`。

- [ ] **Step 4: 接入 WebSocket 下发顺序**

在 `server/app/main.py` 中：

1. 有 `display_action` 时，先发送 `{"type":"display_action","mode":...}`。
2. 发送 `response_text`，包含 `"show_as_answer": answer.show_answer`。
3. 仅当 `show_answer` 为真时调用 `render_answer_pages()`，逐页发送 `display_page`。
4. 之后再发送 `audio_start` 和 PCM 音频。
5. 渲染失败时只记录错误类型，继续 TTS。

在 `server/tests/test_websocket.py` 断言事件顺序、Base64 长度小于 3900 字节，以及屏幕指令不触发 `display_page`。

- [ ] **Step 5: 运行后端相关测试**

Run: `server\.venv\Scripts\python.exe -m pytest server\tests\test_display_commands.py server\tests\test_conversation.py server\tests\test_websocket.py -q`

Expected: PASS。

- [ ] **Step 6: 提交本任务**

```powershell
git add server/app/display_commands.py server/tests/test_display_commands.py server/app/conversation.py server/app/main.py server/tests/test_conversation.py server/tests/test_websocket.py
git commit -m "feat: send display mode and answer pages over websocket"
```

### Task 3: 固件回答位图存储和绘制

**Files:**
- Create: `firmware/main/answer_screen.c`
- Create: `firmware/main/answer_screen.h`
- Create: `firmware/tests/test_answer_screen_contract.py`
- Modify: `firmware/main/display.h`
- Modify: `firmware/main/display.c`
- Modify: `firmware/main/CMakeLists.txt`
- Modify: `firmware/tests/test_display_contract.py`

**Interfaces:**
- Consumes: 校验通过的单页 2176 字节 1-bit 位图。
- Produces: `answer_screen_begin(turn_id)`、`answer_screen_store_page(...)`、`answer_screen_get_page(...)`、`display_show_answer_page()`。

- [ ] **Step 1: 写固件契约测试**

在 `firmware/tests/test_answer_screen_contract.py` 断言：

```python
def test_display_page_enum_keeps_data_and_face():
    header = read("firmware/main/display.h")
    assert "DISPLAY_PAGE_DATA" in header
    assert "DISPLAY_PAGE_FACE" in header
    assert "DISPLAY_PAGE_ANSWER" in header

def test_answer_storage_validates_bitmap_size():
    source = read("firmware/main/answer_screen.c")
    assert "ANSWER_SCREEN_BYTES" in source
    assert "2176" in source or "ANSWER_SCREEN_WIDTH * ANSWER_SCREEN_HEIGHT / 8" in source
```

同时验证 `render_frame`、`draw_open_eye`、`draw_arc` 仍然存在。

- [ ] **Step 2: 运行契约测试确认失败**

Run: `server\.venv\Scripts\python.exe -m pytest firmware\tests\test_answer_screen_contract.py firmware\tests\test_display_contract.py -q`

Expected: FAIL，缺少新枚举和模块。

- [ ] **Step 3: 实现位图存储模块**

`answer_screen.h` 定义：

```c
#define ANSWER_SCREEN_WIDTH 128
#define ANSWER_SCREEN_HEIGHT 136
#define ANSWER_SCREEN_BYTES (ANSWER_SCREEN_WIDTH * ANSWER_SCREEN_HEIGHT / 8)
#define ANSWER_SCREEN_MAX_PAGES 4

esp_err_t answer_screen_init(void);
esp_err_t answer_screen_begin(uint32_t turn_id);
esp_err_t answer_screen_store_page(
    uint32_t turn_id,
    uint8_t page_index,
    uint8_t page_count,
    const uint8_t *pixels,
    size_t length
);
const uint8_t *answer_screen_get_page(uint8_t index, uint8_t *page_count);
void answer_screen_clear(void);
```

位图缓冲区放在 PSRAM，使用互斥锁保护。只接受 `page_count` 为 1 到 4、`page_index < page_count`、`length == 2176` 且 `turn_id` 匹配当前轮次的数据。

- [ ] **Step 4: 实现回答页绘制**

在 `display.h` 的枚举中增加 `DISPLAY_PAGE_ANSWER`。在 `display.c` 中增加 `render_answer_frame()`：

- 背景填黑。
- 顶部用现有 5×7 字体绘制 `YUYU ANSWER`。
- 把 2176 字节位图按行、最高位优先展开为白色 RGB565 像素。
- 底部绘制 `1/2` 形式的页码。
- 没有位图时绘制 `NO TEXT BITMAP`，不崩溃。
- 多页时每 4 秒切换一页。

保留原 `render_frame()` 和数据页刷新逻辑不变。

- [ ] **Step 5: 编译并运行契约测试**

Run: `server\.venv\Scripts\python.exe -m pytest firmware\tests\test_answer_screen_contract.py firmware\tests\test_display_contract.py -q`

Run: PlatformIO 编译 `D:\DevCache\xiaobei-build`。

Expected: 测试 PASS，固件编译无警告失败。

- [ ] **Step 6: 提交本任务**

```powershell
git add firmware/main/answer_screen.c firmware/main/answer_screen.h firmware/main/display.c firmware/main/display.h firmware/main/CMakeLists.txt firmware/tests/test_answer_screen_contract.py firmware/tests/test_display_contract.py
git commit -m "feat: render server-provided answer bitmaps on TFT"
```

### Task 4: 固件模式状态机、30 秒返回与语音控制

**Files:**
- Create: `firmware/main/screen_mode.c`
- Create: `firmware/main/screen_mode.h`
- Create: `firmware/tests/test_screen_mode_contract.py`
- Modify: `firmware/main/voice_session.c`
- Modify: `firmware/main/provisioning.c`
- Modify: `firmware/main/CMakeLists.txt`
- Modify: `firmware/tests/test_voice_transport.py`

**Interfaces:**
- Consumes: `response_text`、`display_page`、`display_action`、`audio_end`、`music_action`、`error`、按键和串口命令。
- Produces: 当前屏幕页、普通基准页、自动返回截止时间。

- [ ] **Step 1: 写状态机契约测试**

在 `firmware/tests/test_screen_mode_contract.py` 验证：

```python
def test_auto_answer_returns_after_30_seconds():
    source = read("firmware/main/screen_mode.c")
    assert "30000" in source
    assert "SCREEN_EVENT_AUDIO_END" in source

def test_manual_mode_cancels_return_timer():
    source = read("firmware/main/screen_mode.c")
    assert "SCREEN_EVENT_SET_MODE" in source
```

在 `test_voice_transport.py` 验证固件解析 `display_page`、`display_action`、`show_as_answer`，并保留 `audio_end` 和 `music_action` 分支。

- [ ] **Step 2: 运行测试确认失败**

Run: `server\.venv\Scripts\python.exe -m pytest firmware\tests\test_screen_mode_contract.py firmware\tests\test_voice_transport.py -q`

Expected: FAIL。

- [ ] **Step 3: 实现独立模式状态机**

在 `screen_mode.h` 定义：

```c
typedef enum {
    SCREEN_MODE_DATA,
    SCREEN_MODE_FACE,
    SCREEN_MODE_ANSWER,
} screen_mode_t;

void screen_mode_init(uint64_t now_ms);
void screen_mode_on_response(uint64_t now_ms, bool show_as_answer);
void screen_mode_on_activity_end(uint64_t now_ms);
void screen_mode_on_set_mode(uint64_t now_ms, screen_mode_t mode, bool manual);
void screen_mode_on_error(uint64_t now_ms);
void screen_mode_tick(uint64_t now_ms);
screen_mode_t screen_mode_current(void);
```

规则：普通回答设当前页为 `ANSWER`；活动结束后记录 `deadline_ms = now_ms + 30000`；`tick` 到期后恢复保存的普通基准页。手动 `SET_MODE` 更新基准页并取消倒计时。新回答覆盖旧截止时间。

- [ ] **Step 4: 接入 WebSocket 和串口**

在 `voice_session.c` 中：

- `response_text` 解析 `show_as_answer`，缺省按真处理；为真时调用 `screen_mode_on_response()` 和 `display_show_answer_page()`。
- `display_page` 用 mbedTLS Base64 解码，校验 2176 字节后写入 `answer_screen`。非法数据丢弃并记录 `display_page_invalid`。
- `display_action` 映射 `data/face/answer` 到 `screen_mode_on_set_mode(..., manual=true)`。
- `audio_end` 在现有播放队列排空之后调用 `screen_mode_on_activity_end()`。
- `music_action`、`error` 和断线也结束当前回答显示活动。
- 显示模式下新的按键录音不改变当前页；收到新回答时更新。

在 `provisioning.c` 中把 `screen` 命令扩展为 `screen [data|face|answer]`，串口切换等同于手动切换并取消自动返回。

- [ ] **Step 5: 运行测试并编译**

Run: `server\.venv\Scripts\python.exe -m pytest firmware\tests\test_screen_mode_contract.py firmware\tests\test_voice_transport.py -q`

Run: PlatformIO 编译通过。

- [ ] **Step 6: 提交本任务**

```powershell
git add firmware/main/screen_mode.c firmware/main/screen_mode.h firmware/main/voice_session.c firmware/main/provisioning.c firmware/main/CMakeLists.txt firmware/tests/test_screen_mode_contract.py firmware/tests/test_voice_transport.py
git commit -m "feat: auto-switch to answer display and support voice screen modes"
```

### Task 5: 部署、文档与实机验收

**Files:**
- Modify: `deploy/install.sh`
- Modify: `deploy/xiaobei.env.example`
- Modify: `README.md`
- Modify: `firmware/README.md`
- Modify: `server/app/main.py`
- Modify: `server/pyproject.toml`
- Modify: `firmware/main/voice_session.c`

**Interfaces:**
- Consumes: 前四个任务完成的接口。
- Produces: 云端字体和 Pillow 依赖、版本 `0.9.8`、完整文档和实机验证记录。

- [ ] **Step 1: 更新安装脚本**

在 `deploy/install.sh` 安装 `fonts-noto-cjk`，并在安装末尾执行字体存在检查。在 `deploy/xiaobei.env.example` 增加：

```dotenv
XIAOBEI_DISPLAY_FONT_PATH=/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc
XIAOBEI_DISPLAY_MAX_PAGES=4
```

- [ ] **Step 2: 更新版本和文档**

把服务端和固件版本更新到 `0.9.8`。在 `README.md` 和 `firmware/README.md` 写明：

- 三种屏幕页及语音切换指令。
- 中文位图协议、128×136 尺寸、1-bit 字节顺序和 4 页上限。
- 30 秒自动返回规则和手动模式不自动返回规则。
- 版本历史记录本次新增能力，以及“固件内置完整中文字库”因 Flash 体积过大而未采用。

- [ ] **Step 3: 运行完整自动测试和构建**

```powershell
$env:TEMP = Join-Path (Get-Location) 'tmp\pytest-temp'
$env:TMP = $env:TEMP
& 'server\.venv\Scripts\python.exe' -m pytest server\tests firmware\tests -q
& 'server\.venv\Scripts\ruff.exe' check server
```

再运行前端测试和构建、PlatformIO 固件编译。Expected: 全部 PASS。

- [ ] **Step 4: 部署云端并烧录固件**

部署到新 ECS 后验证：

1. `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc` 存在。
2. 使用固定问题调用 WebSocket，收到 `response_text`、1 到 4 个 `display_page`、`audio_start`、`audio_end`。
3. 每页 Base64 长度和 JSON 总长度不超过 3900 字节。
4. 关闭字体时 TTS 仍成功，日志不出现回答全文。

固件通过 COM10 烧录，使用 230400 波特率。

- [ ] **Step 5: 实机验收**

依次验证：

1. 问“无锡今天天气怎么样”，屏幕自动出现中文回答，底部有页码。
2. 多页回答每 4 秒翻页。
3. 声音播完后保持回答页，约 30 秒回到数据页。
4. 倒计时期间再次提问，回答页更新且重新计时。
5. 说“显示表情”，立即切到原眼睛页；之后提问，30 秒后回表情页。
6. 说“显示数据页”，切回传感器数据页。
7. 说“显示刚才的回答”，显示最近回答且不自动离开。
8. 串口执行 `screen data`、`screen face`、`screen answer`。
9. 断开热点后无死机，恢复后普通对话仍可显示回答。
10. 连续 20 轮问答和 30 分钟运行后无内存持续增长或屏幕卡死。

- [ ] **Step 6: 提交并推送**

```powershell
git add deploy/install.sh deploy/xiaobei.env.example README.md firmware/README.md server/app/main.py server/pyproject.toml firmware/main/voice_session.c
git commit -m "docs: document answer screen modes for v0.9.8"
git push
```
