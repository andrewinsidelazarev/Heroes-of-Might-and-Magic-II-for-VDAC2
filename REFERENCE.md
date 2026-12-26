# HMM2 v023 reference — бесшовные загрузки, карта на 59 Гц, затемнения по оригиналу

Дата: 2026-09-26

Статус: **опорная версия; проверена в эмуляторах и пользователем в Unreal. На реальной
ZX Evolution v023 ещё не запускалась.**

Исходники для ZX Evolution / TS-Config / VDAC2 / FT812.
Базовая версия — [v022](Pre-releases/v022-2026-09-25-fat32-real-hardware-reference/REFERENCE.md).

## Изменения относительно v022

1. **Скролл карты без перезаливки всего фона.** Кольцевой кэш фона 16x16 слотов
   (`COMPOSITE_RING`): на переходе через тайл в FT812 заливается одна полоса (15 КБ,
   по диагонали 29 КБ) в слоты, которые показанный кадр не читает, вместо всего окна
   (225 КБ, ~9 кадров стоп-кадра). RAM_G: фон `#000000-#043FFF`, атлас объектов с
   `#044000` (освобождено ~210 КБ). Прыжок (мини-карта, Next Hero) — чёрный кадр и
   полная заливка. Откат: `set HMM2_COMPOSITE_RING=0` (SPG побайтно как v022).
2. **SD инициализируется один раз за сеанс.** FAT32-адаптер не повторяет
   CMD0/ACMD41/монтирование и хранит каталог `/Games/HMM2`; полная переинициализация
   только после ошибки обмена (`Fat_NeedInit`).
3. **Страницы карты не перечитываются с SD.** SPG уже содержит все страницы потока
   карты, игра их не меняет. `Adventure_LoadMap` (оверлей `#90`, `map_stream_ovl.asm`)
   читает только страницы, занятые кадрами итога боя (`MapDirtyLo/Hi`); при первом
   входе сверяет пробы страниц. Первый вход и возврат из города — 0 чтений SD
   (было 10712 CMD17), возврат из боя — только страницы кадров итога. `#A9/#AA`
   убраны из потока карты. Таблица потока вынесена из ядра.
4. **Карта на 59 Гц** (было ~29.5 Гц и в v022): блок команд тумана войны собирается
   только при смене origin/разведке/входе на карту и хранится в странице `#94`,
   раскрытие вокруг героя — только при смене его клетки. Display list байт-в-байт
   прежний (13 кадров сценария сверены). Без `CMD_APPEND` (история «рассыпания
   строк» на железе).
5. **Затемнения по OpenHMM2** (`ui_tool.cpp` fadeDisplay: 6 кадров/100 мс; fadeOut
   яркость 213,170,128,85,43 + чёрный; fadeIn 42,85,127,170,212 + обычный): вход и
   выход города (`castle_dialog.cpp:250/480/516`), боя (`battle_interface.cpp:1584/
   1605/1525`, окно итога скрыто), появление карты (`game_startgame.cpp:759`). Оверлей
   под курсором: чёрный RECTS с `LINE_WIDTH 16` (иначе покрытие 13/16), в
   SAVE/RESTORE_CONTEXT; на BT8XXEMU яркость ровно img*a/255.
6. **Курсор сохраняет позицию между экранами:** счётчики Kempston перебазируются
   после каждого обмена с SD и на входе в сцены (переполнение ±127 за секунды без
   опроса уводило курсор); курсор карты на входе берётся из глобальной мыши.
7. **Мини-карта:** разведанное перерисовывается на радаре при каждом входе на карту
   (`Minimap_RepaintExplored`); новая игра сбрасывает туман прошлой партии.
8. Ядро: `p06=12246/12288` (свободно 42 байта).

## Проверки при подготовке v023

```text
build.cmd: OK (sjasmplus 0 errors, 0 warnings)
Core split: p05=12288 bytes, p06=12246 bytes
RAM_DL max frame=7892/8192; RAM_G calculator, SPG build, FT812/RAM_G/DL verify: OK
Физмодель (test_phys_ft812_sim_contract): статика 1.03 кадра/итерацию (59 Гц),
  скролл mean 1.01 / worst 1.15; контроль: полная перезаливка 225 КБ = 9.0 кадра
Регрессии (16, все зелёные): test_scene_fades, test_phys_ft812_sim_contract,
  test_composite_ring_scroll, test_minimap_after_scene, test_cursor_scene_persist,
  test_cursor_menu_to_game, test_map_stream_reload, test_fat32_loader (3 теста,
  8 комбинаций карт), test_sprite_scroll_sync, test_viewport_scroll,
  test_object_view_table_stride, test_background_scroll_monotonic,
  test_battle_result_cache_runtime, test_battle_exit_runtime (fast),
  test_adventure_scrollbar, battle_hang_sim
BT8XXEMU (настоящий эмулятор FT812): кадры затемнения 57 -> 47.1 / 28.4 / 9.4 / 0.0
Unreal (пользователь): курсор при переходах и мини-карта после смены экранов — OK
```

Устаревшие тесты эпохи Codex (подтверждено пользователем, не регрессия):
`test_hero_command`, `test_cursor_input`, `test_battle_reference`.

## Не проверено

- Реальная ZX Evolution: скролл полосами, 59 Гц, затемнения (+14 команд и ~77 тактов
  худшей строки по модели в 5 кадрах перехода), однократная инициализация SD на
  реальных картах, перебазирование Kempston-мыши.
- `Init_Video` читает статус `IN A,(#AF)` при A != 0; на железе игра стартует, но
  зависимость от регистра A — вопрос к проверке (`Init_Video.asm` не менялся).

## Локальная сборка для SD

`Build/SD/Games/HMM2`: `HMM2_VD2.SPG`, шесть PAK и `README.TXT`. Переносить весь
комплект в `/Games/HMM2` на карте; запускать `HMM2_VD2.SPG`. При замене файлов на
карте сначала удалить старый файл, затем записать новый (особенность используемой
ROM). Пользовательский `HMM2.HGS` в комплект не входит.

В обновление v023 входят исходники и документация. Контрольные суммы ниже
относятся к локальной сборке, на которой проводились проверки.

## SHA-256

```text
Build/SD/Games/HMM2/HMM2_VD2.SPG  05BBB6A3811CAB3555E3CCE94A1B573D321ADAF6D4017955C17BA876EBC5B061
Build/SD/Games/HMM2/HMM2MENU.PAK  616DBCD29AC229B0164946B2E1A2C56D40D8E668C80B5459AB28B4965990C2EC
Build/SD/Games/HMM2/HMM2MAP.PAK   80B91080050FC9AC8398F058D1277F46E0E0D290DCAFA97E9B19E8B5C797791C
Build/SD/Games/HMM2/HMM2TOWN.PAK  B7A0572DD4072FDB709A3FDC684DB319C80C567005858EDE10479BE7DE1BA379
Build/SD/Games/HMM2/HMM2BATL.PAK  14834CE5B853AB4B3577A5780CA3551C3BCBA9F9C27A8BF20E9528AB3CFEF7F5
Build/SD/Games/HMM2/HMM2HISC.PAK  DB6FF8F7B64F9B9CC0290F72AB35E8332340E7DFFAA63165EBFE06B11202FDE5
Build/SD/Games/HMM2/HMM2SCN.PAK   F853EE63EF88225EF305A47FB1194EECCD3756B11BF552A32DF23BB5AFC75178
Build/SD/Games/HMM2/README.TXT    FE13C4CF7A8A770130C461AE5A0A179338BE4FC0031E9FF2644A244C273D6E5E
Build/hmm2_vdac2.spg              05BBB6A3811CAB3555E3CCE94A1B573D321ADAF6D4017955C17BA876EBC5B061
Build/Core.bin                    08AEA094F098B9882BD7E2AE2174E1F04EB123501E548A4DF09797DF17799A4A
Build/Core_p05.bin                B4F4F3B209C74835FE700836FAD7747EDDC366744F8357D3BA3E14733C3044A0
Build/Core_p06.bin                1643DA83FCD1612DB7ADF26D4D76EE2AD54CBEDBC09AEA262585380173F59B59
Build/loader_ovl.bin              FF04BDCDD31B569331C1A0536CFA536C09032E32739F88AA257A558CF72C483B
Build/fat32.bin                   86AF2DC79BE7E0D250A6BDB934F69E23015567F34B1AF177A5369C7D7FE15771
Build/fat32-work.bin              6D9B14B6575A24096EFBE510D05395AB2AB9A8715C4CCBCABFE491DA3D11F8DC
Build/battle_result_cache_ovl.bin 8ABEAA36F586074496FAB56DC36545A1CE00A0421145D6903024A76C90FCF997
```
