from __future__ import annotations

import httpx

_WEATHER_CODES = {
    0: "晴",
    1: "大部晴朗",
    2: "局部多云",
    3: "阴",
    45: "有雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "强毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    80: "阵雨",
    81: "较强阵雨",
    82: "强阵雨",
    95: "雷雨",
}


class WeatherClient:
    def __init__(
        self,
        *,
        http_client: httpx.AsyncClient | None = None,
        base_url: str = "https://api.open-meteo.com",
        latitude: float = 31.4912,
        longitude: float = 120.3119,
        location_name: str = "无锡",
    ) -> None:
        self._owns_http = http_client is None
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(10.0),
            follow_redirects=True,
        )
        self.latitude = latitude
        self.longitude = longitude
        self.location_name = location_name

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def current_summary(self) -> str:
        response = await self._http.get(
            f"{self._base_url}/v1/forecast",
            params={
                "latitude": self.latitude,
                "longitude": self.longitude,
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "weather_code,wind_speed_10m"
                ),
                "daily": "precipitation_probability_max",
                "timezone": "Asia/Shanghai",
                "forecast_days": 2,
            },
        )
        response.raise_for_status()
        data = response.json()
        current = data["current"]
        description = _WEATHER_CODES.get(int(current["weather_code"]), "天气未知")
        rain = int(data["daily"]["precipitation_probability_max"][0])
        return (
            f"{self.location_name}当前{current['temperature_2m']}摄氏度，{description}，"
            f"体感{current['apparent_temperature']}摄氏度，未来两小时降雨概率{rain}%。"
        )
