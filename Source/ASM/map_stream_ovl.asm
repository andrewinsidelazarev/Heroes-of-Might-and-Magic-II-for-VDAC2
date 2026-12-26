; ============================================================================
; Загрузка страниц карты из HMM2MAP.PAK только по необходимости (оверлей #90).
;
; SPG (spgbld_vdac2.ini) уже содержит все страницы потока карты, а игра эти
; страницы не меняет: подбор ресурсов, туман и состояние героя живут в
; резиденте и #91. Город и бой пишут только в RAM_G, кроме кэша итога боя,
; который временно занимает #20..#53 и сам помечает их грязными
; (MapLoad_MarkDirty). Поэтому Adventure_LoadMap перечитывает с SD только
; грязный диапазон страниц, а не все 2,7 МБ на каждом входе.
;
; Первый вызов сверяет пробы (4 байта на страницу, generated_map_probe.inc):
; если SPG собран без страниц карты, помечаются все страницы.
; Вызов: резидентный Adventure_LoadMap через Scene_RunOvl (slot3 = #90).
; ============================================================================

MapState:       DEFB 0                  ; 0 = пробы ещё не проверены, 1 = диапазон отслеживается
MapDirtyLo:     DEFB #FF                ; грязные страницы [Lo..Hi]; Lo > Hi — всё в ОЗУ
MapDirtyHi:     DEFB #00
MapStreamPos:   DEFW 0                  ; логический сектор текущей записи в HMM2MAP.PAK

; Расширить грязный диапазон до [B..C]. Портит A.
MapLoad_MarkDirty:
                LD   A, (MapDirtyLo)
                CP   B
                JR   C, .hi                 ; Lo < B: нижняя граница уже ниже
                LD   A, B
                LD   (MapDirtyLo), A
.hi:            LD   A, (MapDirtyHi)
                CP   C
                RET  NC                     ; Hi >= C
                LD   A, C
                LD   (MapDirtyHi), A
                RET

; OUT: A=0 все пробы совпали, A=1 есть расхождение. Страница пробы временно
; в slot2: код исполняется в slot3, стек в slot1, прерывания запрещены.
MapLoad_VerifyProbes:
                LD   HL, MapProbeTable
                LD   C, MAP_PROBE_COUNT
.page:          LD   A, (HL)                ; страница
                INC  HL
                LD   E, (HL)
                INC  HL
                LD   D, (HL)                ; смещение 0..#3FFC
                INC  HL
                SetPage2_A
                LD   A, D
                OR   #80
                LD   D, A                   ; DE = #8000 + смещение
                LD   B, 4
.byte:          LD   A, (DE)
                CP   (HL)
                JR   NZ, .bad
                INC  DE
                INC  HL
                DJNZ .byte
                DEC  C
                JR   NZ, .page
                LD   A, CorePage + 1
                SetPage2_A
                XOR  A
                RET
.bad:           LD   A, CorePage + 1
                SetPage2_A
                LD   A, 1
                RET

; OUT: A=0 страницы карты в ОЗУ, A=1 загрузка не удалась (диапазон остаётся
; грязным, следующий вход повторит).
MapLoad_Run:
                LD   A, (MapState)
                OR   A
                JR   NZ, .tracked
                INC  A
                LD   (MapState), A
                CALL MapLoad_VerifyProbes
                OR   A
                JR   Z, .tracked
                LD   BC, #00FF              ; SPG без карты: читать все страницы
                CALL MapLoad_MarkDirty
.tracked:       LD   A, (MapDirtyHi)
                LD   B, A
                LD   A, (MapDirtyLo)
                CP   B
                JR   Z, .load
                JR   C, .load
                XOR  A                      ; диапазон пуст: SD не нужна
                RET
.load:          LD   HL, MapPakName
                LD   DE, MenuNameBuf
                LD   BC, 13
                LDIR
                CALL Loader_Init
                CALL Loader_Mount
                JR   NC, .fail
                LD   HL, MenuNameBuf
                CALL Loader_OpenFile
                JR   NC, .fail
                LD   HL, MAP_BODY_SECTOR
                LD   (MapStreamPos), HL
                LD   HL, MapStreamTable
.entry:         LD   C, (HL)                ; страница назначения
                INC  HL
                LD   B, (HL)                ; число секторов записи
                INC  HL
                PUSH HL
                LD   A, (MapDirtyLo)
                LD   E, A
                LD   A, C
                CP   E
                JR   C, .next               ; страница < Lo
                LD   A, (MapDirtyHi)
                CP   C
                JR   C, .next               ; Hi < страница
                PUSH BC
                LD   HL, (MapStreamPos)
                CALL Loader_SeekSector      ; позиция записи; чтение пропустит FAT без данных
                POP  BC
                PUSH BC
                LD   HL, 0
                CALL Loader_ReadSectors     ; B секторов -> страница C (портит HL/BC/A/IX)
                POP  BC
                JR   C, .readFail           ; CF=1 — ошибка чтения
.next:          LD   HL, (MapStreamPos)
                LD   E, B
                LD   D, 0
                ADD  HL, DE
                LD   (MapStreamPos), HL
                POP  HL
                PUSH HL
                LD   DE, MapStreamTable + MAP_STREAM_COUNT * 2
                OR   A
                SBC  HL, DE
                POP  HL
                JR   C, .entry
                LD   A, #FF                 ; все грязные страницы загружены
                LD   (MapDirtyLo), A
                XOR  A
                LD   (MapDirtyHi), A
                RET
.readFail:      POP  HL
.fail:          LD   A, 1
                RET

                include "generated_map_stream.inc"
                include "generated_map_probe.inc"
                ASSERT MAP_PROBE_COUNT > 0 && MAP_PROBE_COUNT < 256
