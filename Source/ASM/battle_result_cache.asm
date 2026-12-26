; ============================================================================
; Кэш анимации результата боя в страничном ОЗУ ZX-Evo.
;
; Старый путь для КАЖДОГО кадра выполнял SD init/mount/open/seek, читал
; 55 секторов в RAWPAK_BUF_PAGE и тут же передавал их в FT812 RAM_G. На
; реальном компьютере это связывало частоту анимации со скоростью SD-карты.
;
; Новый путь один раз загружает ТЕКУЩУЮ последовательность (максимум 30 кадров)
; в страницы #20-#53. Эти страницы принадлежат Adventure-фону, в бою не нужны
; и штатно восстанавливаются Adventure_LoadMap при выходе из боя. Кадры после
; этого передаются DMA_RAM_SPI из ОЗУ ZX-Evo в FT812 RAM_G без участия SD/Z80.
;
; Вход BattleResultCache_StreamFrame:
;   E      = плоский номер кадра 0..100;
;   D.bit0 = номер ping-pong буфера RAM_G;
;   D.bit7 = принудительно перечитать последовательность (первый кадр окна).
;
; Процедура живёт в отдельном slot3-оверлее HMM2_RESULT_CACHE_PAGE. Вызывающий
; battle.asm обращается к ней через резидентный Scene_RunOvl.
; ============================================================================

BATTLE_RESULT_CACHE_FIRST_PAGE   EQU #20
BATTLE_RESULT_CACHE_PAGE_SECTORS EQU 32
BATTLE_RESULT_CACHE_MAX_SECTORS  EQU BattleResultAnimLose1FrameCount * BATTLE_RESULT_ANIM_SECTORS
BATTLE_RESULT_CACHE_PAGE_COUNT   EQU (BATTLE_RESULT_CACHE_MAX_SECTORS + BATTLE_RESULT_CACHE_PAGE_SECTORS - 1) / BATTLE_RESULT_CACHE_PAGE_SECTORS
BATTLE_RESULT_CACHE_LAST_PAGE    EQU BATTLE_RESULT_CACHE_FIRST_PAGE + BATTLE_RESULT_CACHE_PAGE_COUNT - 1
BATTLE_RESULT_LOSS2_BASE         EQU BATTLE_RESULT_LOSS_BASE + BattleResultAnimLose1FrameCount

                ASSERT BATTLE_RESULT_CACHE_PAGE_COUNT == 52
                ASSERT BATTLE_RESULT_CACHE_LAST_PAGE == #53
                ASSERT BATTLE_RESULT_CACHE_LAST_PAGE <= #8F

; Показать один кадр. При смене последовательности сначала целиком наполнить
; кэш; между соседними кадрами одной последовательности SD больше не трогаем.
BattleResultCache_StreamFrame:
                LD   A, E
                LD   (BRC_RequestFrame), A
                LD   A, D
                LD   (BRC_RequestFlags), A
                CALL BRC_SelectSequence
                LD   A, (BRC_RequestFlags)
                BIT  7, A
                JR   NZ, .load
                LD   A, (BRC_WantedSeq)
                LD   HL, BRC_CachedSeq
                CP   (HL)
                JR   Z, .copy
.load:          LD   A, #FF
                LD   (BRC_CachedSeq), A             ; частичный кэш никогда не считаем готовым
                CALL BRC_LoadSequence
                LD   A, (BRC_WantedSeq)
                LD   HL, BRC_CachedSeq
                CP   (HL)
                JR   NZ, .poll                       ; ошибка SD: оставить предыдущий кадр
.copy:          CALL BRC_CopyFrame
.poll:          JP   Input_Poll                      ; клавиатура, Kempston и мышь после короткой RAM-копии

; Разобрать плоский индекс и сохранить номер последовательности, локальный
; кадр, первый сектор в PAK и полный размер последовательности в секторах.
BRC_SelectSequence:
                LD   A, (BRC_RequestFrame)
                CP   BATTLE_RESULT_VICTORY_END
                JR   C, .win
                CP   BATTLE_RESULT_LOSS2_BASE
                JR   C, .lose1
                CP   BATTLE_RESULT_LOSS_LOOP_BASE
                JR   C, .lose2
.lose3:         SUB  BATTLE_RESULT_LOSS_LOOP_BASE
                LD   (BRC_LocalFrame), A
                LD   A, 3
                LD   (BRC_WantedSeq), A
                LD   HL, BattleResultAnimLose3FirstSec
                LD   (BRC_FirstSector), HL
                LD   HL, BattleResultAnimLose3FrameCount * BATTLE_RESULT_ANIM_SECTORS
                LD   (BRC_SequenceSectors), HL
                RET
.lose2:         SUB  BATTLE_RESULT_LOSS2_BASE
                LD   (BRC_LocalFrame), A
                LD   A, 2
                LD   (BRC_WantedSeq), A
                LD   HL, BattleResultAnimLose2FirstSec
                LD   (BRC_FirstSector), HL
                LD   HL, BattleResultAnimLose2FrameCount * BATTLE_RESULT_ANIM_SECTORS
                LD   (BRC_SequenceSectors), HL
                RET
.lose1:         SUB  BATTLE_RESULT_LOSS_BASE
                LD   (BRC_LocalFrame), A
                LD   A, 1
                LD   (BRC_WantedSeq), A
                LD   HL, BattleResultAnimLose1FirstSec
                LD   (BRC_FirstSector), HL
                LD   HL, BattleResultAnimLose1FrameCount * BATTLE_RESULT_ANIM_SECTORS
                LD   (BRC_SequenceSectors), HL
                RET
.win:           LD   (BRC_LocalFrame), A
                XOR  A
                LD   (BRC_WantedSeq), A
                LD   HL, BattleResultAnimWinFirstSec
                LD   (BRC_FirstSector), HL
                LD   HL, BattleResultAnimWinFrameCount * BATTLE_RESULT_ANIM_SECTORS
                LD   (BRC_SequenceSectors), HL
                RET

; Открыть HMM2BATL.PAK один раз и последовательно заполнить кэш страницами
; по 32 сектора. Loader_ReadSectors сам сохраняет/возвращает slot3=#90.
BRC_LoadSequence:
                ; Кадры займут страницы карты #20..: пометить их грязными ДО записи,
                ; чтобы Adventure_LoadMap перечитал именно их (map_stream_ovl.asm).
                LD   HL, (BRC_SequenceSectors)
                LD   DE, BATTLE_RESULT_CACHE_PAGE_SECTORS - 1
                ADD  HL, DE
                ADD  HL, HL
                ADD  HL, HL
                ADD  HL, HL                         ; H = ceil(секторов / 32) = число страниц
                LD   A, H
                ADD  A, BATTLE_RESULT_CACHE_FIRST_PAGE - 1
                LD   C, A
                LD   B, BATTLE_RESULT_CACHE_FIRST_PAGE
                CALL MapLoad_MarkDirty
                LD   HL, BRC_PakName
                LD   DE, MenuNameBuf
                LD   BC, 13
                LDIR
                CALL Loader_Init
                CALL Loader_Mount
                JR   NC, .fail
                LD   HL, MenuNameBuf
                CALL Loader_OpenFile
                JR   NC, .fail
                LD   HL, (BRC_FirstSector)
                CALL Loader_SeekSector
                LD   HL, (BRC_SequenceSectors)
                LD   (BRC_RemainingSectors), HL
                LD   A, BATTLE_RESULT_CACHE_FIRST_PAGE
                LD   (BRC_DstPage), A
.loop:          LD   HL, (BRC_RemainingSectors)
                LD   A, H
                OR   A
                JR   NZ, .full
                LD   A, L
                OR   A
                JR   Z, .done
                CP   BATTLE_RESULT_CACHE_PAGE_SECTORS
                JR   C, .have_chunk
.full:          LD   A, BATTLE_RESULT_CACHE_PAGE_SECTORS
.have_chunk:    LD   (BRC_ChunkSectors), A
                LD   B, A
                LD   A, (BRC_DstPage)
                LD   C, A
                LD   HL, 0
                CALL Loader_ReadSectors
                JR   C, .fail                       ; RawPak_ReadSectors: CF=1 означает ошибку
                CALL Input_Poll                     ; не копить PS/2 FIFO во время единственной предзагрузки
                LD   A, (BRC_DstPage)
                INC  A
                LD   (BRC_DstPage), A
                LD   A, (BRC_ChunkSectors)
                LD   E, A
                LD   D, 0
                LD   HL, (BRC_RemainingSectors)
                OR   A
                SBC  HL, DE
                LD   (BRC_RemainingSectors), HL
                JR   .loop
.done:          LD   A, (BRC_WantedSeq)
                LD   (BRC_CachedSeq), A
                RET
.fail:          LD   A, #FF
                LD   (BRC_CachedSeq), A
                RET

; Скопировать локальный кадр из упакованного кэша в выбранный RAM_G ping.
; Кадр может пересечь две или три 16К-страницы, поэтому каждый DMA-кусок
; ограничен концом физической страницы. SD-карта, raw_pak и цикл Z80 OTIR
; в горячем пути не вызываются.
BRC_CopyFrame:
                LD   A, (BRC_LocalFrame)
                LD   B, A
                LD   HL, 0
                LD   DE, BATTLE_RESULT_ANIM_SECTORS
                OR   A
                JR   Z, .offset_ready
.mul:           ADD  HL, DE
                DJNZ .mul
.offset_ready:  LD   A, L
                AND  BATTLE_RESULT_CACHE_PAGE_SECTORS - 1
                LD   (BRC_CopySectorInPage), A
                LD   B, 5                           ; page delta = sector index / 32
.shift:         SRL  H
                RR   L
                DJNZ .shift
                LD   A, L
                ADD  A, BATTLE_RESULT_CACHE_FIRST_PAGE
                LD   (BRC_CopyPage), A
                LD   A, BATTLE_RESULT_ANIM_SECTORS
                LD   (BRC_CopyRemaining), A
                LD   A, (BRC_RequestFlags)
                AND  1
                JR   NZ, .buf1
                LD   DE, BATTLE_RESULT_ANIM_RAMG0 & #FFFF
                LD   A, BATTLE_RESULT_ANIM_RAMG0 >> 16
                JR   .dst_ready
.buf1:          LD   DE, BATTLE_RESULT_ANIM_RAMG1 & #FFFF
                LD   A, BATTLE_RESULT_ANIM_RAMG1 >> 16
.dst_ready:     LD   (BRC_CopyDstLo), DE
                LD   (BRC_CopyDstHi), A
.copy_loop:     LD   A, (BRC_CopySectorInPage)
                LD   B, A
                LD   A, BATTLE_RESULT_CACHE_PAGE_SECTORS
                SUB  B                              ; A = секторов до конца текущей страницы
                LD   B, A
                LD   A, (BRC_CopyRemaining)
                CP   B
                JR   C, .chunk_ready
                LD   A, B
.chunk_ready:   LD   (BRC_CopyChunk), A
                CALL BRC_DmaChunk
                LD   A, (BRC_CopyRemaining)
                LD   HL, BRC_CopyChunk
                SUB  (HL)
                LD   (BRC_CopyRemaining), A
                JR   Z, .copy_done
                LD   A, (BRC_CopyPage)
                INC  A
                LD   (BRC_CopyPage), A
                XOR  A
                LD   (BRC_CopySectorInPage), A
                JR   .copy_loop
.copy_done:     RET

; Один page-local кусок ОЗУ -> SPI FT812. Размер задаётся целым числом 512-Б
; burst'ов, поэтому DMALEN=#FF, DMANUM=sectors-1. Источник задаётся физической
; страницей и не требует ремапа slot2. После DMA вручную продвинуть RAM_G dst.
BRC_DmaChunk:
                FT_ON
                LD   A, (BRC_CopyDstHi)              ; FT812 write header: 1,0,address[21:0]
                OR   #80
                OUT  (SPI_DATA), A
                LD   A, (BRC_CopyDstLo + 1)
                OUT  (SPI_DATA), A
                LD   A, (BRC_CopyDstLo)
                OUT  (SPI_DATA), A

                LD   BC, DMASADDRL
                XOR  A                               ; offset low = 0 (все куски посекторные)
                OUT  (C), A
                INC  B                               ; #1B = DMASADDRH
                LD   A, (BRC_CopySectorInPage)
                ADD  A, A                            ; offset high = sector * #0200
                OUT  (C), A
                INC  B                               ; #1C = DMASADDRX
                LD   A, (BRC_CopyPage)
                OUT  (C), A                          ; физическая 16К-страница источника

                LD   BC, DMALEN
                LD   A, #FF                          ; burst = 512 байт = 256 слов
                OUT  (C), A
                INC  B                               ; #27 = DMACTR
                INC  B                               ; #28 = DMANUM
                LD   A, (BRC_CopyChunk)
                DEC  A
                OUT  (C), A
                DEC  B                               ; #27 = DMACTR
                LD   A, DMA_RAM_SPI
                OUT  (C), A                          ; запуск RAM -> активный SPI
                LD   BC, DMASTATUS
.wait:          IN   F, (C)
                JP   M, .wait
                FT_OFF

                LD   A, (BRC_CopyChunk)              ; RAM_G dst += sectors * 512
                ADD  A, A
                LD   D, A
                LD   E, 0
                LD   HL, (BRC_CopyDstLo)
                ADD  HL, DE
                LD   (BRC_CopyDstLo), HL
                RET  NC
                LD   A, (BRC_CopyDstHi)
                INC  A
                LD   (BRC_CopyDstHi), A
                RET

; Состояние находится в физической странице #90 и сохраняется между вызовами.
; bit7 первого кадра всё равно принудительно обновляет кэш после Adventure.
BRC_CachedSeq:          DEFB #FF
BRC_WantedSeq:          DEFB #FF
BRC_RequestFrame:       DEFB 0
BRC_RequestFlags:       DEFB 0
BRC_LocalFrame:         DEFB 0
BRC_DstPage:            DEFB 0
BRC_ChunkSectors:       DEFB 0
BRC_FirstSector:        DEFW 0
BRC_SequenceSectors:    DEFW 0
BRC_RemainingSectors:   DEFW 0
BRC_CopyPage:           DEFB 0
BRC_CopySectorInPage:   DEFB 0
BRC_CopyRemaining:      DEFB 0
BRC_CopyChunk:          DEFB 0
BRC_CopyDstLo:          DEFW 0
BRC_CopyDstHi:          DEFB 0
BRC_PakName:            DEFB "HMM2BATL.PAK", 0
