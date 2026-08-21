LINUX SERVER NOTLARI
====================
Bu klasor Linux sunucuya gecis icin sablon icerir.
- turan.service: /opt/turanai altinda servis olarak calistirma sablonu.
- docker-compose.yml: Ollama'yi localhost'a bagli Docker servisi olarak calistirma sablonu.

Varsayilan Control Room 127.0.0.1'e baglanir. Uzak erisim icin settings.json icinde remote etkinlestirilirse token zorunlu olur.
Internet'e dogrudan port acmak yerine VPN/tunnel kullanmak daha guvenlidir.
