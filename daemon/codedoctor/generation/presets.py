"""Generation service presets: where a service lives and how its jobs are asked for, polled and fetched.

Like codedoctor/providers.py, a preset only pre-fills a service (address, usual key variable, the request shape of its API).
No model names are written here (the user's rule: such a list goes stale the day a model comes out): the model is what the
service itself lists (models_path), or what the user types. Every field stays editable in 设置 → 生成服务, because services
change their APIs; the shapes below follow each service's public documentation as of 2026-11.

Template fields (adapter.fill): {prompt} {model} {image} {duration} {duration:str} {aspect_ratio} {size} {size_star}
{width} {height} {voice}; in poll and download paths {id}; in retrieve_path {result}.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class GenPreset:
    id: str
    name: str
    kind: str  # video | image | audio
    base_url: str
    key_env: str | None
    api: dict = field(default_factory=dict, hash=False, compare=False)
    note: str = ""
    docs: str = ""  # where the service names its models, for a service that does not list them (models_path "")


OPENAI_IMAGES = {"submit_path": "/images/generations", "body": {"model": "{model}", "prompt": "{prompt}", "n": 1, "size": "{size}"},
                 "poll_path": "", "result_path": "data.0.url", "result_b64_path": "data.0.b64_json", "error_path": "error.message",
                 "models_path": "/models"}
OPENAI_SPEECH = {"submit_path": "/audio/speech",
                 "body": {"model": "{model}", "input": "{prompt}", "voice": "{voice}", "response_format": "mp3"},
                 "poll_path": "", "result_path": "@body", "error_path": "error.message", "models_path": "/models"}
JOB = {"submit_path": "/tasks", "body": {"model": "{model}", "prompt": "{prompt}", "image": "{image}", "duration": "{duration}",
                                         "aspect_ratio": "{aspect_ratio}"},
       "id_path": "id", "poll_path": "/tasks/{id}", "status_path": "status", "done": ["succeeded", "completed", "success"],
       "failed": ["failed", "error", "cancelled", "canceled"], "result_path": "output.url|output.0|output|url", "error_path": "error.message|error",
       "models_path": ""}
DASHSCOPE_TASK = {"headers": {"X-DashScope-Async": "enable"}, "id_path": "output.task_id", "poll_path": "/tasks/{id}",
                  "status_path": "output.task_status", "done": ["SUCCEEDED"], "failed": ["FAILED", "CANCELED", "UNKNOWN"],
                  "error_path": "output.message|message", "models_path": ""}
REPLICATE = {"submit_path": "/models/{model}/predictions",
             "body": {"input": {"prompt": "{prompt}", "image": "{image}", "duration": "{duration}", "aspect_ratio": "{aspect_ratio}"}},
             "id_path": "id", "poll_path": "/predictions/{id}", "status_path": "status", "done": ["succeeded"], "failed": ["failed", "canceled"],
             "result_path": "output.0|output", "error_path": "error", "cancel_path": "/predictions/{id}/cancel", "cancel_method": "POST",
             "models_path": ""}

PRESETS: tuple[GenPreset, ...] = (
    # --- video: jobs that are submitted, polled and fetched -------------------------------------------------------------------
    GenPreset("openai-video", "OpenAI 视频 (Sora)", "video", "https://api.openai.com/v1", "OPENAI_API_KEY", {
        "submit_path": "/videos", "body": {"model": "{model}", "prompt": "{prompt}", "seconds": "{duration:str}", "size": "{size}"},
        "id_path": "id", "poll_path": "/videos/{id}", "status_path": "status", "done": ["completed"], "failed": ["failed"],
        "download_path": "/videos/{id}/content", "error_path": "error.message", "models_path": "/models"}),
    GenPreset("dashscope-video", "通义万相视频 (阿里云百炼)", "video", "https://dashscope.aliyuncs.com/api/v1", "DASHSCOPE_API_KEY", {
        **DASHSCOPE_TASK, "submit_path": "/services/aigc/video-generation/video-synthesis",
        "body": {"model": "{model}", "input": {"prompt": "{prompt}", "img_url": "{image}"}, "parameters": {"duration": "{duration}", "size": "{size_star}"}},
        "result_path": "output.video_url"}),
    GenPreset("ark-video", "豆包视频 (火山方舟)", "video", "https://ark.cn-beijing.volces.com/api/v3", "ARK_API_KEY", {
        "submit_path": "/contents/generations/tasks",
        "body": {"model": "{model}", "content": [{"type": "text", "text": "{prompt}[[ --ratio {aspect_ratio}]][[ --duration {duration}]]"},
                                                 {"type": "image_url", "image_url": {"url": "{image}"}}]},
        "id_path": "id", "poll_path": "/contents/generations/tasks/{id}", "status_path": "status", "done": ["succeeded"],
        "failed": ["failed", "cancelled", "expired"], "result_path": "content.video_url", "error_path": "error.message", "models_path": ""},
        note="模型名填推理接入点 ID 或模型 ID"),
    GenPreset("zhipu-video", "智谱清影 (CogVideoX)", "video", "https://open.bigmodel.cn/api/paas/v4", "ZHIPUAI_API_KEY", {
        "submit_path": "/videos/generations", "body": {"model": "{model}", "prompt": "{prompt}", "image_url": "{image}", "duration": "{duration}"},
        "id_path": "id", "poll_path": "/async-result/{id}", "status_path": "task_status", "done": ["SUCCESS"], "failed": ["FAIL"],
        "result_path": "video_result.0.url", "error_path": "error.message", "models_path": ""}),
    GenPreset("minimax-video", "MiniMax 海螺视频", "video", "https://api.minimaxi.com/v1", "MINIMAX_API_KEY", {
        "submit_path": "/video_generation",
        "body": {"model": "{model}", "prompt": "{prompt}", "first_frame_image": "{image}", "duration": "{duration}"},
        "id_path": "task_id", "poll_path": "/query/video_generation?task_id={id}", "status_path": "status", "done": ["Success"],
        "failed": ["Fail"], "result_path": "file_id", "retrieve_path": "/files/retrieve?file_id={result}",
        "retrieve_url_path": "file.download_url", "error_path": "base_resp.status_msg", "models_path": "",
        "ok_path": "base_resp.status_code", "ok_values": [0]},
        note="海外账号用 https://api.minimax.io/v1",
        docs="https://platform.minimax.cn/docs/api-reference/video-generation-t2v"),
    # MiniMax's second video interface (docs read 2026-12-06): POST /v2/video_generation (the root, no /v1) with content items,
    # a resolution and a duration that are always sent (values below: a cheap test clip unless the AI asks for more), the task
    # asked at GET /v2/query/video_generation/{id}, its file at task.content.url, a refusal as {"error": {"message"}} with an HTTP error
    GenPreset("minimax-video-v2", "MiniMax H3 视频", "video", "https://api.minimaxi.com", "MINIMAX_API_KEY", {
        "submit_path": "/v2/video_generation",
        "body": {"model": "{model}",
                 "content": [{"type": "text", "text": "{prompt}"},
                             {"type": "image_url", "image_url": {"url": "{image}"}, "role": "first_frame"}],
                 "resolution": "{resolution}", "duration": "{duration}", "ratio": "{aspect_ratio}"},
        "id_path": "task_id", "poll_path": "/v2/query/video_generation/{id}", "status_path": "task.status|status",
        "done": ["succeeded"], "failed": ["failed", "cancelled"], "result_path": "task.content.url|content.url",
        "error_path": "task.error.message|error.message", "models_path": "",
        "values": {"resolution": "480P", "duration": 5, "aspect_ratio": "16:9"}},
        note="模型名自己填，最便宜的是 MiniMax-H3-Lite，用 480P。画面大小、时长和比例的初始值（480P、5 秒、16:9）可以在“接口细节”的 values 里改。"
             "海外账号用 https://api.minimax.io，也可以用 https://api.minimax.cn",
        docs="https://platform.minimax.cn/docs/api-reference/video-generation-v2-create"),
    GenPreset("siliconflow-video", "硅基流动视频", "video", "https://api.siliconflow.cn/v1", "SILICONFLOW_API_KEY", {
        "submit_path": "/video/submit", "body": {"model": "{model}", "prompt": "{prompt}", "image_size": "{size}", "image": "{image}"},
        "id_path": "requestId", "poll_path": "/video/status", "poll_method": "POST", "poll_body": {"requestId": "{id}"},
        "status_path": "status", "done": ["Succeed"], "failed": ["Failed"], "result_path": "results.videos.0.url", "error_path": "reason",
        "models_path": "/models"}),
    GenPreset("google-veo", "Google Veo (Gemini API)", "video", "https://generativelanguage.googleapis.com/v1beta", "GEMINI_API_KEY", {
        "auth": "header:x-goog-api-key", "submit_path": "/models/{model}:predictLongRunning",
        "body": {"instances": [{"prompt": "{prompt}"}], "parameters": {"aspectRatio": "{aspect_ratio}", "durationSeconds": "{duration}"}},
        "id_path": "name", "poll_path": "/{id}", "status_path": "done", "done": ["true"], "failed": [],
        "result_path": "response.generateVideoResponse.generatedSamples.0.video.uri", "download_auth": True, "error_path": "error.message",
        "models_path": "/models"}),
    GenPreset("replicate-video", "Replicate (视频)", "video", "https://api.replicate.com/v1", "REPLICATE_API_TOKEN", REPLICATE,
              note="模型名写成 作者/模型"),
    GenPreset("custom-video", "自定义 (任务式视频接口)", "video", "", None, JOB,
              note="提交任务、查询状态、下载结果：在“接口细节”里填写这个服务的路径和字段位置"),
    # --- image -------------------------------------------------------------------------------------------------------------------
    GenPreset("openai-image", "OpenAI 图片", "image", "https://api.openai.com/v1", "OPENAI_API_KEY", OPENAI_IMAGES),
    GenPreset("dashscope-image", "通义万相图片 (阿里云百炼)", "image", "https://dashscope.aliyuncs.com/api/v1", "DASHSCOPE_API_KEY", {
        **DASHSCOPE_TASK, "submit_path": "/services/aigc/text2image/image-synthesis",
        "body": {"model": "{model}", "input": {"prompt": "{prompt}"}, "parameters": {"size": "{size_star}", "n": 1}},
        "result_path": "output.results.0.url"}),
    GenPreset("ark-image", "豆包图片 (火山方舟)", "image", "https://ark.cn-beijing.volces.com/api/v3", "ARK_API_KEY", {
        **OPENAI_IMAGES, "body": {"model": "{model}", "prompt": "{prompt}", "size": "{size}", "image": "{image}", "response_format": "url"},
        "models_path": ""}, note="模型名填推理接入点 ID 或模型 ID"),
    GenPreset("zhipu-image", "智谱 CogView", "image", "https://open.bigmodel.cn/api/paas/v4", "ZHIPUAI_API_KEY", {
        **OPENAI_IMAGES, "body": {"model": "{model}", "prompt": "{prompt}", "size": "{size}"}, "models_path": ""}),
    GenPreset("siliconflow-image", "硅基流动图片", "image", "https://api.siliconflow.cn/v1", "SILICONFLOW_API_KEY", {
        **OPENAI_IMAGES, "body": {"model": "{model}", "prompt": "{prompt}", "image_size": "{size}", "image": "{image}"},
        "result_path": "images.0.url|data.0.url"}),
    GenPreset("replicate-image", "Replicate (图片)", "image", "https://api.replicate.com/v1", "REPLICATE_API_TOKEN", REPLICATE,
              note="模型名写成 作者/模型"),
    GenPreset("custom-image", "自定义 (OpenAI 兼容图片接口)", "image", "", None, OPENAI_IMAGES,
              note="任何兼容 /images/generations 的服务：填地址，需要密钥就填密钥"),
    # on this computer: no key, nothing spent, no approval asked, and data marked local only may go to them (generation.is_local)
    GenPreset("sdwebui-image", "Stable Diffusion WebUI / Forge (本机)", "image", "http://127.0.0.1:7860", None, {
        "submit_path": "/sdapi/v1/txt2img", "body": {"prompt": "{prompt}", "width": "{width}", "height": "{height}", "steps": 25,
                                                  "override_settings": {"sd_model_checkpoint": "{model}"}},
        "poll_path": "", "result_path": "images.0.url", "result_b64_path": "images.0", "error_path": "detail|error|message",
        "models_path": "/sdapi/v1/sd-models"}, note="WebUI 启动时要加 --api；模型从 WebUI 已有的模型里选"),
    GenPreset("local-image", "本机图片 (OpenAI 兼容，如 LocalAI)", "image", "http://127.0.0.1:8080/v1", None, OPENAI_IMAGES,
              note="本机的 OpenAI 兼容图片服务：地址改成它监听的端口"),
    # --- audio: speech and music ---------------------------------------------------------------------------------------------------
    GenPreset("openai-speech", "OpenAI 语音合成", "audio", "https://api.openai.com/v1", "OPENAI_API_KEY", OPENAI_SPEECH,
              note="在“接口细节”的 values 里填一个音色（voice），AI 没指定音色时用它"),
    GenPreset("siliconflow-speech", "硅基流动语音合成", "audio", "https://api.siliconflow.cn/v1", "SILICONFLOW_API_KEY", OPENAI_SPEECH,
              note="在“接口细节”的 values 里填一个音色（voice），AI 没指定音色时用它"),
    # MiniMax speech (T2A v2, synchronous): the voice sits in voice_setting, the audio comes back as hex in data.audio, and a
    # refusal is an HTTP 200 with base_resp.status_code other than 0 (docs read 2026-11-28)
    GenPreset("minimax-speech", "MiniMax 语音合成", "audio", "https://api.minimaxi.com/v1", "MINIMAX_API_KEY", {
        "submit_path": "/t2a_v2",
        "body": {"model": "{model}", "text": "{prompt}", "stream": False,
                 "voice_setting": {"voice_id": "{voice}", "speed": 1, "vol": 1, "pitch": 0},
                 "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3", "channel": 1},
                 "language_boost": "auto", "output_format": "hex"},
        "poll_path": "", "result_hex_path": "data.audio", "result_mime": "audio/mpeg", "result_path": "data.audio_url",
        "ok_path": "base_resp.status_code", "ok_values": [0], "error_path": "base_resp.status_msg", "models_path": "",
        "values": {"voice": "male-qn-qingse"}},
              note="海外账号用 https://api.minimax.io/v1。音色（voice）在“接口细节”的 values 里改，例如 male-qn-qingse、"
                   "English_expressive_narrator；完整列表见 MiniMax 文档的系统音色",
              docs="https://platform.minimax.cn/docs"),
    GenPreset("local-speech", "本机语音合成 (OpenAI 兼容，如 Kokoro)", "audio", "http://127.0.0.1:8880/v1", None, OPENAI_SPEECH,
              note="Kokoro-FastAPI 默认在 8880 端口；模型和音色照这个服务的说明填；其他本机服务改成它的地址"),
    GenPreset("replicate-audio", "Replicate (音乐和声音)", "audio", "https://api.replicate.com/v1", "REPLICATE_API_TOKEN", REPLICATE,
              note="模型名写成 作者/模型"),
    GenPreset("custom-speech", "自定义 (OpenAI 兼容语音接口)", "audio", "", None, OPENAI_SPEECH,
              note="任何兼容 /audio/speech 的服务"),
    GenPreset("custom-audio", "自定义 (任务式音频接口)", "audio", "", None, JOB,
              note="提交任务、查询状态、下载结果：在“接口细节”里填写这个服务的路径和字段位置"),
)
BY_ID = {p.id: p for p in PRESETS}
KINDS = ("video", "image", "audio")


def preset(pid: str, kind: str = "video") -> GenPreset:
    return BY_ID.get(pid) or BY_ID[{"video": "custom-video", "image": "custom-image", "audio": "custom-audio"}.get(kind, "custom-video")]
