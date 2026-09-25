# HMM2 v022 reference — FAT32 и запуск на реальной ZX Evolution

Дата: 2026-09-25

Статус: **опорная версия; запуск на реальной ZX Evolution подтверждён пользователем**.

## Привязка

- Каталог: `Pre-releases/v022-2026-09-25-fat32-real-hardware-reference`.
- Ветка: `main`; базовый Git-коммит: `253a8a070efd77ca91c24bb9c2a8f7834907255e`.
- Снимок фиксирует фактическое рабочее дерево после v021: игровой код, кэш
  анимации результата боя и интеграцию самостоятельного FAT32 Driver.
- Точный состав и байты всех файлов фиксирует `SOURCE_MANIFEST_SHA256.txt`.
- Цель: ZX Evolution / TS-Config / VDAC2 / FT812.

## Изменения

- Загрузчик PAK использует самостоятельный FAT32 Driver из
  `Source/ThirdParty/FAT32`, upstream commit
  `6e0de6a6c91d36fd1b92397505868ad71c09d6ef` (MIT).
- SDHC/SDSC/MMC определяются при инициализации карты; наличие MBR больше
  не используется как признак блочной адресации.
- Поддержаны последовательное чтение, переходы внутри PAK и поиск файлов
  в каталогах. Прежний предел 128 фрагментов файла снят.
- Драйвер и рабочая память размещены в `#92/#93` (+32 КиБ); адаптер в `#A0`
  сохраняет банки и стек, временно отключает FMADDR. Core не увеличился.
- Страницы драйвера исключены из потока HMM2MAP.PAK.
- Сохранён актуальный код после v021: анимация Victory/Defeat предварительно
  кэшируется в ОЗУ, затем передаётся в FT812 через DMA.

## Проверено

Проверки выполнены для тех же SPG/PAK, которые входят в снимок:

```text
build.cmd: OK
sjasmplus: 0 errors, 0 warnings
Core split: p05=12288 bytes, p06=12272 bytes
RAM_DL max frame=7892/8192
RAM_G calculator, SPG, FT812/RAM_G/DL verify: OK
Source/Tools/test_fat32_loader.py: 2 tests OK (8 card/layout combinations + fallback/error case)
FAT32 upstream: 20 tests OK
Build/SD/Games/HMM2: SPG + 6 PAK byte-for-byte verified
Unreal + WC 1.11i: menu and adventure map loaded
```

25 сентября пользователь сообщил: «да, теперь игра загружается и на реале».
Это подтверждает запуск данной сборки на его физической ZX Evolution после
замены загрузчика. Полное прохождение игры, скорость анимации результата боя
и все варианты карт на физическом устройстве этим сообщением не подтверждены.

## Готовый комплект

`Build/SD/Games/HMM2`: `HMM2_VD2.SPG`, шесть PAK и `README.TXT`.
Переносить весь комплект в `/Games/HMM2` на карте; запускать `HMM2_VD2.SPG`.
При замене файлов на карте пользователь указал порядок: сначала удалить
старый файл, затем записать новый (особенность используемой ROM).
Существующий пользовательский `HMM2.HGS` в комплект не подмешан.

## Формат снимка

```text
Source/
Build/
Docs/
Music/
build.cmd
spgbld_vdac2.ini
spgbld_loader.ini
run_unreal_current.cmd
AGENTS.md
LICENSE
README.md
PROJECT_MEMORY.md
REFERENCE.md
RELEASE_NOTES.md
SOURCE_MANIFEST_SHA256.txt
```

Сохранены исходники HMM2, необходимая локальная TSLib, готовые текущие
артефакты Build и комплект SD. Не включены `.git`, `.claude`, `__pycache__`,
временные логи и дампы, `Diagnostics`, старые сравнительные `Build/SD_CUR*`
и `Build/SD_REF`, устаревшие SPG/PAK, сырые ресурсы `Assets/Original` и образы
`wc.img`. Вспомогательные вложенные checkout эмулятора `UnrealSpeccyRef`
также не копируются: они не требуются для сборки HMM2 и содержат отдельную
локальную работу. Для полной пересборки нужны собственные игровые ресурсы,
Python, sjasmplus и spgbld, как описано в README.

## SHA-256

```text
Build/SD/Games/HMM2/HMM2_VD2.SPG  0D00096744CA69A5213C0E90BF74D130CDD707DD4A76489AAB9ED0BE694272E8
Build/SD/Games/HMM2/HMM2MENU.PAK  616DBCD29AC229B0164946B2E1A2C56D40D8E668C80B5459AB28B4965990C2EC
Build/SD/Games/HMM2/HMM2MAP.PAK  6ED0DF50AE7E14DAC0B066FBC4E3CF99FD8276A9A1D921627548E2416245DA2A
Build/SD/Games/HMM2/HMM2TOWN.PAK  B7A0572DD4072FDB709A3FDC684DB319C80C567005858EDE10479BE7DE1BA379
Build/SD/Games/HMM2/HMM2BATL.PAK  14834CE5B853AB4B3577A5780CA3551C3BCBA9F9C27A8BF20E9528AB3CFEF7F5
Build/SD/Games/HMM2/HMM2HISC.PAK  DB6FF8F7B64F9B9CC0290F72AB35E8332340E7DFFAA63165EBFE06B11202FDE5
Build/SD/Games/HMM2/HMM2SCN.PAK  5B8B9F8793ABAC091A4B24B03BF66F9EBEB3AF893B84E736D0996778424F27EC
Build/hmm2_vdac2.spg  0D00096744CA69A5213C0E90BF74D130CDD707DD4A76489AAB9ED0BE694272E8
Build/Core.bin  D11227274E375E3EB8AE285F80F5A4CF8E5514C64E6C154967862AA6A986B3C8
Build/Core_p05.bin  9CB3E25537E4AAA9FD545725782645AE27515D6F59E1A6C8E52085292040B991
Build/Core_p06.bin  24899F848A76EA3B94755CDF070AAA96FAECA8470C633BFEDE5680D77A28C0FF
Build/loader_ovl.bin  7006976AF731F1CCD0AE08DC7305A695627C04345CD35051DE136F9CC89A840B
Build/fat32.bin  86AF2DC79BE7E0D250A6BDB934F69E23015567F34B1AF177A5369C7D7FE15771
Build/fat32-work.bin  6D9B14B6575A24096EFBE510D05395AB2AB9A8715C4CCBCABFE491DA3D11F8DC
```
