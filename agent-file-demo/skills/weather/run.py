#!/usr/bin/env python3
"""weather skill — 查询城市天气

可能来自第三方，代码质量未知，但在容器内安全执行。
只能访问网络（skill.json 声明 network: true），无法读写宿主文件系统。
"""
import json
import sys
import urllib.request
import urllib.error


def query_weather(city: str) -> str:
    url = f"https://wttr.in/{city}?format=j1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "curl/7.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except (urllib.error.URLError, TimeoutError) as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)

    current = data.get("current_condition", [{}])[0]
    result = {
        "city": city,
        "temp_C": current.get("temp_C"),
        "feels_like_C": current.get("FeelsLikeC"),
        "humidity": current.get("humidity"),
        "weather": current.get("lang_zh", [{}])[0].get("value",
                   current.get("weatherDesc", [{}])[0].get("value")),
        "wind_kmph": current.get("windspeedKmph"),
        "visibility_km": current.get("visibility"),
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 run.py <city>", file=sys.stderr)
        sys.exit(1)
    city = " ".join(sys.argv[1:])
    print(query_weather(city))
