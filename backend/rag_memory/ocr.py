import asyncio
import base64
import re
import subprocess
import tempfile
from pathlib import Path

import httpx

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024

_POWERSHELL_OCR_SCRIPT = r"""
param([string]$ImagePath)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
  $netTask = $asTask.Invoke($null, @($WinRtTask))
  $netTask.Wait(-1) | Out-Null
  $netTask.Result
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
  throw "Windows OCR 引擎不可用，请确认系统已安装中文语言包。"
}
$res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
($res.Lines | ForEach-Object { $_.Text }) -join "`n"
"""


def clean_ocr_text(raw: str) -> str:
    lines = []
    for line in raw.splitlines():
        compact = re.sub(
            r"(?<=[\u4e00-\u9fff，。、；：！？（）【】“”《》])\s+(?=[\u4e00-\u9fff，。、；：！？（）【】“”《》])",
            "",
            line.strip(),
        )
        compact = re.sub(r"\s{2,}", " ", compact)
        if compact:
            lines.append(compact)
    return "\n".join(lines).strip()


def _run_windows_ocr_sync(image_bytes: bytes, suffix: str) -> str:
    with tempfile.TemporaryDirectory(prefix="career_ocr_") as tmp:
        img_path = Path(tmp) / f"upload{suffix}"
        ps_path = Path(tmp) / "ocr.ps1"
        img_path.write_bytes(image_bytes)
        ps_path.write_text(_POWERSHELL_OCR_SCRIPT, encoding="utf-8-sig")
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), str(img_path)],
            capture_output=True,
            timeout=25,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="ignore").strip()
            raise RuntimeError(f"本机 Windows OCR 识别失败：{err[:200] or '请检查图片格式'}")
        raw = proc.stdout.decode("utf-8", errors="ignore")
        return clean_ocr_text(raw)


async def extract_text_windows_ocr(image_bytes: bytes, suffix: str) -> str:
    return await asyncio.to_thread(_run_windows_ocr_sync, image_bytes, suffix)


async def extract_text_vision_llm(
    image_bytes: bytes,
    mime_type: str,
    api_base_url: str,
    api_key: str,
    model: str,
) -> str:
    b64 = base64.b64encode(image_bytes).decode("ascii")
    url = api_base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "请完整提取这张截图中的所有文字，整理为清晰的 Markdown 笔记（保留标题、题目列表、代码关键词和要点），不要凭空编造截图里没有的内容。",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                    },
                ],
            }
        ],
    }
    async with httpx.AsyncClient(timeout=45) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        return str(content).strip()
