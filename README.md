# Heroes of Might and Magic II for ZX Evolution / TS-Config / VDAC2

Играбельный порт Heroes of Might and Magic II для ZX Evolution с TS-Config и
VDAC2/FT812. Проект использует Z80-ядро, страничную упаковку SPG, потоковую
загрузку сцен из PAK-файлов и build-time конвертацию оригинальных ресурсов HMM2.

Текущая опорная версия: [v022 от 2026-09-25](Pre-releases/v022-2026-09-25-fat32-real-hardware-reference/REFERENCE.md).
Она включает самостоятельный FAT32 Driver и готовый комплект
[Build/SD/Games/HMM2](Pre-releases/v022-2026-09-25-fat32-real-hardware-reference/Build/SD/Games/HMM2).
Пользователь подтвердил запуск этой сборки на реальной ZX Evolution после
замены загрузчика, устранившей белый экран при запуске.

## Реализовано

- Подключена реальная локальная TSLib с FT812 и TS-Config include.
- Работает аппаратный вывод VDAC2/FT812: физический режим 1024×768, логическая
  игровая система координат 640×480, VSync и DMA/CMD-конвейер.
- Зафиксирован и используется конвейер игровых данных: карты MX2/MP2, terrain,
  объекты, герои, города, армии, монстры, бой и сценовые PAK-пакеты.
- Реализованы конвертеры AGG, ICN, TIL, карт, палитровой графики, атласов,
  анимаций и FT812-friendly форматов.
- Реализована карта приключений: реальная карта и ресурсы HMM2, прокрутка,
  мини-карта, fog of war, анимация воды и объектов, поиск пути, маршруты,
  перемещение и полная анимация героя по направлениям.
- Работают игровые объекты, подбор ресурсов, очки движения, завершение хода,
  смена дня, вражеский герой и переход в бой при столкновении.
- Реализованы главное меню, New Game, выбор сценария и экран рекордов.
- Реализован экран города: здания, подсказки, найм существ, экономика,
  гарнизон, таверна, рынок и колодец.
- Реализован боевой экран: движение, ближняя и дальняя атака, анимации,
  снаряды, курсоры, статусные строки, окна помощи, настройки скорости,
  AI противника и итог победы/поражения.
- Работает единый ввод с клавиатуры, Kempston Joystick и Kempston Mouse.
- Музыка `MIDIxxxx.XMI` конвертируется через MIDI в поток событий и
  воспроизводится аппаратным SAM2695 MIDI-синтезатором ZX Evolution.
- Сцены и данные загружаются с SD из `HMM2MENU.PAK`, `HMM2TOWN.PAK`,
  `HMM2BATL.PAK`, `HMM2HISC.PAK`, `HMM2MAP.PAK` и `HMM2SCN.PAK`.
- Самостоятельный FAT32 Driver инициализирует SDHC/SDSC/MMC и читает PAK
  независимо от предварительной инициализации карты Commander. Код и рабочая
  память занимают страницы `#92/#93`; подробности — [FAT32_LOADER.md](Docs/FAT32_LOADER.md).

Проект продолжает развиваться в сторону более полного соответствия оригинальной
HMM2/OpenHMM2. Это уже не стартовый каркас: основные игровые экраны и сквозной
playable-сценарий реализованы, но полный объём оригинальной игры ещё не перенесён.

## Сборка

Требуются Python 3, `sjasmplus` и `spgbld`. Пути к инструментам можно передать
через переменные окружения:

```bat
set SJASMPLUS=C:\z80\tsconf_project\exe\sjasmplus\sjasmplus.exe
set SPGBLD=C:\z80\tsconf_project\exe\spgbld\spgbld.exe
build.cmd
```

Скрипт конвертирует игровые данные, собирает Z80-код и scene overlays, создаёт
SPG/PAK-файлы и проверяет лимиты RAM_G, RAM_DL и FT812 display list.

Основной результат:

```text
Build/hmm2_vdac2.spg
```

Для локального Unreal используйте канонический запуск:

```bat
run_unreal_current.cmd
```

Он сначала собирает проект, синхронизирует standalone SPG и все PAK-файлы в
`Desktop\unreal_x64\wc.img`, перечитывает их с проверкой SHA-256 и только затем
запускает один обычный видимый Unreal. Это существенно для боя: код battle
overlay загружается из `HMM2SCN.PAK`, поэтому одного свежего SPG недостаточно.

Запускать его следует только когда уже готов конкретный runtime proof и можно
сразу начать работу. Допустим ровно один видимый foreground-экземпляр: никогда
не запускать Unreal hidden/background, не оставлять его idle и не держать
несколько экземпляров. После proof эмулятор сразу закрывается. Бой проверяется
вручную по одному ходу, без Auto, если пользователь прямо не попросил Auto.

Короткий набор профильных регрессий:

```bat
python Source\Tools\battle_hang_sim.py
python Source\Tools\test_battle_reference.py
python Source\Tools\test_adventure_scrollbar.py
```

`battle_hang_sim.py` — конечный анализатор известного зависания связанного
лучника, а не Z80-эмулятор и не замена видимому runtime proof в Unreal.

В v022 проверено:

```text
sjasmplus: 0 errors, 0 warnings
Core split: p05=12288 bytes, p06=12272 bytes
RAM_DL max frame=7892/8192
RAM_G calculator: OK
SPG build: OK
FT812/RAM_G/DL verify: OK
FAT32 Driver: 20 tests OK
Loader: SDHC/SDSC v1/v2/MMC, MBR/LBA0, fragmentation/seek/EOF/errors OK
Unreal + WC 1.11i: menu and adventure map OK
ZX Evolution: startup confirmed by user
```

Оригинальные игровые ресурсы не распространяются в репозитории. Для локальной
сборки требуются собственные файлы Heroes of Might and Magic II в
`Assets/Original`.

## Структура проекта

```text
Source/ASM/       Z80, TS-Config, FT812 и игровая логика
Source/Tools/     конвертеры, упаковщики, симуляторы и regression-тесты
Docs/TSLib/       локальная TSLib и include для целевой платформы
Docs/             архитектура, карта памяти и описание подсистем
Music/            исходные XMI и промежуточные MIDI
Build/            SPG, PAK и результаты сборки
Pre-releases/     опорные версии проекта с исходниками
```

## Память и опорная версия

Перед изменением проекта необходимо прочитать:

- [PROJECT_MEMORY.md](PROJECT_MEMORY.md) — накопленная память проекта,
  архитектурные решения, аппаратные ограничения и подтверждённые milestones.
- [REFERENCE.md](REFERENCE.md) — состояние текущей опорной версии v022.

Целевая платформа проекта — только VDAC2/FT812. ZX bitmap/border fallback не
используется.
