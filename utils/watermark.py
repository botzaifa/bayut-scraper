import requests, os, time, tempfile
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path
from pixelbin.utils.url import url_to_obj, obj_to_url
from pixelbin.utils.url import url_to_obj, obj_to_url

def upload_to_pixelbin(client, url):
    """Upload remote URL to PixelBin using a temporary file and return the uploaded URL."""
    r = requests.get(url, stream=True, timeout=20)
    r.raise_for_status()
    fname = Path(urlsplit(url).path).name or f"image_{int(time.time())}.jpg"
    suffix = "." + fname.split(".")[-1] if "." in fname else ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(r.content)
        tmp_path = tmp.name
    try:
        with open(tmp_path, "rb") as f:
            # usage may differ depending on pixelbin SDK version; this is a common pattern
            result = client.uploader.upload(
                file=f,
                name=fname,
                path="",
                format=fname.split(".")[-1],
                access="public-read",
                overwrite=True
            )
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass
    # result may contain 'url' or 'data' depending on SDK; be defensive:
    if isinstance(result, dict):
        return result.get("url") or result.get("data", {}).get("url") or result.get("data", {}).get("originalUrl")
    return None

def build_transform_url(asset_url, *, remove_text=True, remove_logo=True, out_format="png"):
    obj = url_to_obj(asset_url)
    transforms, wm_values = [], []
    if remove_text: wm_values.append({"key": "rem_text", "value": "true"})
    if remove_logo: wm_values.append({"key": "rem_logo", "value": "true"})
    if wm_values:
        transforms.append({"plugin": "wm", "name": "remove", "values": wm_values})
    transforms.append({"plugin": "t", "name": "toFormat", "values": [{"key": "f", "value": out_format}]})
    obj["transformations"] = transforms
    return obj_to_url(obj)