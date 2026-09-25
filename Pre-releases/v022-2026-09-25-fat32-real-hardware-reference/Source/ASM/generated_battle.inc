; Сгенерировано Source/Tools/battle_pack.py — экран боя (Grass, потоковый HMM2BATL.PAK).
                ifndef _HMM2_GENERATED_BATTLE_
                define _HMM2_GENERATED_BATTLE_

BATTLE_PAL_RAMG      EQU #000000
BATTLE_TOP_RAMG      EQU #067E70
BATTLE_BOT_RAMG      EQU #08D670
BATTLE_SHADOW_PAL_RAMG EQU #002414
BATTLE_HOVER_SHADOW_PAL_RAMG EQU #002434
BATTLE_SHADOW_RAMG   EQU #002454
BATTLE_CONTOUR_PAL_RAMG EQU #002D44
BATTLE_RESULT_FADE_PALETTE EQU 5
BATTLE_RESULT_FADE_STEPS EQU 5
BATTLE_RESULT_FADE_DURATION_MS EQU 300
BATTLE_RESULT_FADE_STEP_MS EQU 60
BATTLE_RESULT_FADE_STEP_TICKS EQU 3
BATTLE_RESULT_FADE_STAGE_STRIDE EQU 544
BATTLE_RESULT_FADE_PAL_RAMG EQU #000460
BATTLE_RESULT_FADE_END_RAMG EQU #000F00
BATTLE_HEX_LUT_W EQU 45
BATTLE_HEX_LUT_H EQU 43
BATTLE_HEX_LUT_Y0 EQU 5

Battle_DL:
                FT_CLEAR_COLOR_RGB 0, 0, 0
                FT_CLEAR 1, 1, 1
                FT_SCISSOR_XY 0, 0
                FT_SCISSOR_SIZE 1024, 768
                FT_COLOR_RGB 255, 255, 255
                FT_COLOR_A 255
                FT_BITMAP_HANDLE 0
                FT_CELL 0
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_B 0
                FT_BITMAP_TRANSFORM_C 0
                FT_BITMAP_TRANSFORM_D 0
                FT_BITMAP_TRANSFORM_E 160
                FT_BITMAP_TRANSFORM_F 0
                FT_VERTEX_TRANSLATE_X 0
                FT_VERTEX_TRANSLATE_Y 0
                FT_BLEND_FUNC FT_SRC_ALPHA, FT_ONE_MINUS_SRC_ALPHA
                FT_BITMAP_LAYOUT_H 0, 0
                FT_BITMAP_SIZE_H 0, 0
Battle_DL_PaletteSource:
                FT_PALETTE_SOURCE BATTLE_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE BATTLE_TOP_RAMG
                FT_BITMAP_LAYOUT FT_PALETTED4444, 640, 240
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 1024, 384
                FT_VERTEX2F 0, 0
                FT_BITMAP_SOURCE BATTLE_BOT_RAMG
                FT_BITMAP_LAYOUT FT_PALETTED4444, 640, 240
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 1024, 384
                FT_VERTEX2F 0, 6144
                FT_END
Battle_DL_SIZE EQU $ - Battle_DL

Battle_Shadow_Pre_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_E 160
                FT_PALETTE_SOURCE BATTLE_SHADOW_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE BATTLE_SHADOW_RAMG
                FT_BITMAP_LAYOUT FT_PALETTED4444, 44, 52
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 70, 83
Battle_Shadow_Pre_DL_SIZE EQU $ - Battle_Shadow_Pre_DL
Battle_HoverShadow_Palette_DL:
                FT_PALETTE_SOURCE BATTLE_HOVER_SHADOW_PAL_RAMG
Battle_HoverShadow_Palette_DL_SIZE EQU $ - Battle_HoverShadow_Palette_DL
Battle_Shadow_Post_DL:
                FT_END
Battle_Shadow_Post_DL_SIZE EQU $ - Battle_Shadow_Post_DL

Battle_Contour_Begin_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_E 160
                FT_PALETTE_SOURCE BATTLE_CONTOUR_PAL_RAMG
                FT_BEGIN FT_BITMAPS
Battle_Contour_Begin_DL_SIZE EQU $ - Battle_Contour_Begin_DL
Battle_Contour_End_DL:
                FT_VERTEX_TRANSLATE_X 0
                FT_VERTEX_TRANSLATE_Y 0
                FT_END
                FT_COLOR_RGB 255, 255, 255
Battle_Contour_End_DL_SIZE EQU $ - Battle_Contour_End_DL
Battle_Contour_Ofs0_DL:
                FT_VERTEX_TRANSLATE_X 26
                FT_VERTEX_TRANSLATE_Y 0
Battle_Contour_Ofs1_DL:
                FT_VERTEX_TRANSLATE_X -26
                FT_VERTEX_TRANSLATE_Y 0
Battle_Contour_Ofs2_DL:
                FT_VERTEX_TRANSLATE_X 0
                FT_VERTEX_TRANSLATE_Y 26
Battle_Contour_Ofs3_DL:
                FT_VERTEX_TRANSLATE_X 0
                FT_VERTEX_TRANSLATE_Y -26
BATTLE_CONTOUR_OFS_SIZE EQU Battle_Contour_Ofs1_DL - Battle_Contour_Ofs0_DL
BattleContourOfsTab:
                DEFW Battle_Contour_Ofs0_DL, Battle_Contour_Ofs1_DL
                DEFW Battle_Contour_Ofs2_DL, Battle_Contour_Ofs3_DL

BATTLE_STATUS_PAL_RAMG EQU #002F44
Battle_Status_Begin_DL:
                FT_BITMAP_TRANSFORM_A 256   ; НАТИВНО (×1): ×1.6 NEAREST рвёт глифы (см. fonts-native-no-1p6-upscale)
                FT_BITMAP_TRANSFORM_E 256
Battle_Status_PaletteSource:
                FT_PALETTE_SOURCE BATTLE_STATUS_PAL_RAMG
                FT_BEGIN FT_BITMAPS
Battle_Status_Begin_DL_SIZE EQU $ - Battle_Status_Begin_DL
Battle_ResultStatusPaletteSource:     ; bright override after the self-modified faded field palette
                FT_PALETTE_SOURCE BATTLE_STATUS_PAL_RAMG
Battle_ResultStatus_Begin_DL_SIZE EQU $ - Battle_Status_Begin_DL
Battle_Status_End_DL:
                FT_END
Battle_Status_End_DL_SIZE EQU $ - Battle_Status_End_DL
BattleStatusButtonPreTab:
                DEFW Battle_Status_Pre_0, Battle_Status_Pre_1, Battle_Status_Pre_2
Battle_Status_Pre_0:
                FT_BITMAP_SOURCE #003144
                FT_BITMAP_LAYOUT FT_PALETTED4444, 338, 22
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 338, 22
Battle_Status_Pre_1:
                FT_BITMAP_SOURCE #004E50
                FT_BITMAP_LAYOUT FT_PALETTED4444, 341, 27
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 341, 27
Battle_Status_Pre_2:
                FT_BITMAP_SOURCE #007248
                FT_BITMAP_LAYOUT FT_PALETTED4444, 174, 27
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 174, 27
BATTLE_STATUS_PRE_SIZE EQU Battle_Status_Pre_1 - Battle_Status_Pre_0
BattleStatusButtonVertTab:             ; Status::_lowerText at logical y=463, center X=512
                FT_VERTEX2F 5488, 11852
                FT_VERTEX2F 5472, 11852
                FT_VERTEX2F 6800, 11852
BATTLE_STATUS_BUTTON_COUNT EQU 3

EVT_ENTRY_SIZE EQU 5
BATTLE_EVENT_CACHE EQU #4500          ; lower-RAM cache, adventure and battle are exclusive
BattleEvtAtkTab EQU BATTLE_EVENT_CACHE + (GDBattleEvtAtkTab - GDBattleEventCache)
BattleEvtDmgSfx EQU BATTLE_EVENT_CACHE + (GDBattleEvtDmgSfx - GDBattleEventCache)
BattleEvtSpace EQU BATTLE_EVENT_CACHE + (GDBattleEvtSpace - GDBattleEventCache)
BattleEvtPerishTab EQU BATTLE_EVENT_CACHE + (GDBattleEvtPerishTab - GDBattleEventCache)
BattleEvtDigitTab EQU BATTLE_EVENT_CACHE + (GDBattleEvtDigitTab - GDBattleEventCache)
BattleEvtMoveHead EQU BATTLE_EVENT_CACHE + (GDBattleEvtMoveHead - GDBattleEventCache)
BattleEvtMoveNameTab EQU BATTLE_EVENT_CACHE + (GDBattleEvtMoveNameTab - GDBattleEventCache)
BattleEvtMoveFrom EQU BATTLE_EVENT_CACHE + (GDBattleEvtMoveFrom - GDBattleEventCache)
BattleEvtMoveMid EQU BATTLE_EVENT_CACHE + (GDBattleEvtMoveMid - GDBattleEventCache)
BattleEvtMoveEnd EQU BATTLE_EVENT_CACHE + (GDBattleEvtMoveEnd - GDBattleEventCache)
BattleEvtComma EQU BATTLE_EVENT_CACHE + (GDBattleEvtComma - GDBattleEventCache)
BattleEvtMoveDigitTab EQU BattleEvtDigitTab ; тот же normalWhite FONT ×1.6
BattleShootHeadTab EQU BATTLE_EVENT_CACHE + (GDBattleShootHeadTab - GDBattleEventCache)
BattleShootTailPl EQU BATTLE_EVENT_CACHE + (GDBattleShootTailPl - GDBattleEventCache)
BattleShootTailSg EQU BATTLE_EVENT_CACHE + (GDBattleShootTailSg - GDBattleEventCache)
BattleStatusHeadTab EQU BATTLE_EVENT_CACHE + (GDBattleStatusHeadTab - GDBattleEventCache)
BattleStatusHere EQU BATTLE_EVENT_CACHE + (GDBattleStatusHere - GDBattleEventCache)
BattleStatusInfo EQU BATTLE_EVENT_CACHE + (GDBattleStatusInfo - GDBattleEventCache)
BattleTurnHead EQU BATTLE_EVENT_CACHE + (GDBattleTurnHead - GDBattleEventCache)
Battle_PanelPressed0_DL EQU BATTLE_EVENT_CACHE + (GDBattle_PanelPressed0_DL - GDBattleEventCache)
Battle_PanelPressed1_DL EQU BATTLE_EVENT_CACHE + (GDBattle_PanelPressed1_DL - GDBattleEventCache)
Battle_PanelPressed2_DL EQU BATTLE_EVENT_CACHE + (GDBattle_PanelPressed2_DL - GDBattleEventCache)
BATTLE_PANEL_PRESSED_DL_SIZE EQU 24
BattlePanelPressedTab: DEFW Battle_PanelPressed0_DL, Battle_PanelPressed1_DL, Battle_PanelPressed2_DL
BATTLE_EVENT_CACHE_LEN EQU GDBattleEventCacheEnd - GDBattleEventCache
                ASSERT BATTLE_EVENT_CACHE_LEN > 256 && BATTLE_EVENT_CACHE_LEN < 512

BATTLE_YELLOW_PAL_RAMG EQU #0626E8
Battle_WinTitle_Begin_DL:              ; пролог заголовка победы (жёлтая палитра, нативно)
                FT_BITMAP_TRANSFORM_A 256
                FT_BITMAP_TRANSFORM_E 256
                FT_PALETTE_SOURCE BATTLE_YELLOW_PAL_RAMG
                FT_BEGIN FT_BITMAPS
Battle_WinTitle_Begin_DL_SIZE EQU $ - Battle_WinTitle_Begin_DL
WIN_TEXT_REC EQU 11
BATTLE_WIN_TEXT_COUNT EQU 13

BATTLE_WIN_DLG_RAMG EQU #02D400
Battle_WinDlg_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_E 160
                FT_BITMAP_LAYOUT_H 0, 0
                FT_BITMAP_SIZE_H 587, 729
                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG
                FT_BITMAP_LAYOUT FT_PALETTED4444, 367, 456
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 587, 729
                FT_VERTEX2F 3481, 307
                FT_BITMAP_SIZE_H 0, 0
                FT_END
Battle_WinDlg_DL_SIZE EQU $ - Battle_WinDlg_DL
Battle_WinOkayPressed_DL:             ; SYSTEM[2] over restored button background
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_C 0
                FT_BITMAP_TRANSFORM_E 160
Battle_WinDlg_PaletteSource:
                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE #0561B8
                FT_BITMAP_LAYOUT FT_PALETTED4444, 95, 25
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 152, 40
                FT_VERTEX2F 6963, 10803
                FT_END
Battle_WinOkayPressed_DL_SIZE EQU $ - Battle_WinOkayPressed_DL
BattleResultOkRect:                   ; logical 640x480 hit rectangle
                DEFW 272, 367, 422, 447

; OpenHMM2 DialogBattleSummary result animation; each PAK entry is self-contained
BATTLE_RESULT_ANIM_DELAY_MS EQU 75
BATTLE_RESULT_ANIM_FRAME_COUNT EQU 101
BATTLE_RESULT_ANIM_SEQ_COUNT EQU 4
BATTLE_RESULT_ANIM_SEQ_REC EQU 0       ; zero-byte EQU metadata; flat sectors are contiguous
BATTLE_RESULT_BANNER_W EQU 223
BATTLE_RESULT_BANNER_H EQU 125
BATTLE_RESULT_BANNER_BYTES EQU 27875
BATTLE_RESULT_BANNER_SECTORS EQU 55
BATTLE_RESULT_ANIM_FIRST_SEC EQU 2344
BATTLE_RESULT_PING0_RAMG EQU #0B3000
BATTLE_RESULT_PING1_RAMG EQU #0B9E00
BATTLE_RESULT_SACRIFICIAL_BASE EQU #0B3000
BATTLE_RESULT_SACRIFICIAL_DATA_END EQU #0F0CAC
BATTLE_RESULT_PING_RESERVED_END EQU #0C0C00
BATTLE_CURSOR_RAMG_BASE EQU #0EE518
BATTLE_CURSOR_RAMG_BYTES EQU 10132
BATTLE_RESULT_PERSISTENT_BASE EQU #0F0CAC
BATTLE_RESULT_ANIM_SEC EQU BATTLE_RESULT_ANIM_FIRST_SEC
BATTLE_RESULT_ANIM_SECTORS EQU BATTLE_RESULT_BANNER_SECTORS
BATTLE_RESULT_ANIM_RAMG0 EQU BATTLE_RESULT_PING0_RAMG
BATTLE_RESULT_ANIM_RAMG1 EQU BATTLE_RESULT_PING1_RAMG
BATTLE_RESULT_VICTORY_BASE EQU 0
BATTLE_RESULT_VICTORY_END EQU 20       ; exclusive
BATTLE_RESULT_LOSS_BASE EQU 20
BATTLE_RESULT_LOSS_LOOP_BASE EQU 79   ; CMBTLOS3.ICN visible frames 1..22 loop
BATTLE_RESULT_ANIM_COUNT EQU 101
; Zero-byte per-sequence audit metadata; sectors are contiguous base + flat*55
BattleResultAnimWinFirstSec EQU 2344   ; WINCMBT.ICN visible frames 1..20 loop
BattleResultAnimWinFrameCount EQU 20
BattleResultAnimWinNextSeq EQU 0
BattleResultAnimLose1FirstSec EQU 3444   ; CMBTLOS1.ICN visible frames 1..30 once
BattleResultAnimLose1FrameCount EQU 30
BattleResultAnimLose1NextSeq EQU 2
BattleResultAnimLose2FirstSec EQU 5094   ; CMBTLOS2.ICN visible frames 1..29 once
BattleResultAnimLose2FrameCount EQU 29
BattleResultAnimLose2NextSeq EQU 3
BattleResultAnimLose3FirstSec EQU 6689   ; CMBTLOS3.ICN visible frames 1..22 loop
BattleResultAnimLose3FrameCount EQU 22
BattleResultAnimLose3NextSeq EQU 3
Battle_ResultAnim_Pre_DL:             ; WinDlg immediately before it owns transform/palette
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_LAYOUT FT_PALETTED4444, 223, 125
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 356, 200
Battle_ResultAnim_Pre_DL_SIZE EQU $ - Battle_ResultAnim_Pre_DL
Battle_ResultAnimSrc0_DL:
                FT_BITMAP_SOURCE #0B3000
BATTLE_RESULT_ANIM_SRC_DL_SIZE EQU $ - Battle_ResultAnimSrc0_DL
Battle_ResultAnimSrc1_DL:
                FT_BITMAP_SOURCE #0B9E00
Battle_ResultAnim_Post_DL:
                FT_VERTEX2F 5324, 1254
                FT_END
Battle_ResultAnim_Post_DL_SIZE EQU $ - Battle_ResultAnim_Post_DL

BATTLE_UNIT_PAL_RAMG EQU #000200
Battle_Units_Begin_DL:
Battle_Units_PaletteSource:
                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG
                FT_BEGIN FT_BITMAPS
Battle_Units_Begin_DL_SIZE EQU $ - Battle_Units_Begin_DL
Battle_Units_End_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_C 0
                FT_END
Battle_Units_End_DL_SIZE EQU $ - Battle_Units_End_DL
BATTLE_NGROUPS EQU 22
BATTLE_GRP_STATIC EQU 0
BATTLE_GRP_IDLE1 EQU 1
BATTLE_GRP_IDLE2 EQU 2
BATTLE_GRP_IDLE3 EQU 3
BATTLE_GRP_MOVE_MAIN EQU 4
BATTLE_GRP_ATTACK1 EQU 5
BATTLE_GRP_ATTACK1_END EQU 6
BATTLE_GRP_ATTACK2 EQU 7
BATTLE_GRP_ATTACK2_END EQU 8
BATTLE_GRP_ATTACK3 EQU 9
BATTLE_GRP_ATTACK3_END EQU 10
BATTLE_GRP_SHOOT1 EQU 11
BATTLE_GRP_SHOOT1_END EQU 12
BATTLE_GRP_SHOOT2 EQU 13
BATTLE_GRP_SHOOT2_END EQU 14
BATTLE_GRP_SHOOT3 EQU 15
BATTLE_GRP_SHOOT3_END EQU 16
BATTLE_GRP_DEATH EQU 17
BATTLE_GRP_WINCE_UP EQU 18
BATTLE_GRP_WINCE_END EQU 19
BATTLE_GRP_FLY_UP EQU 20
BATTLE_GRP_FLY_LAND EQU 21
Battle_Unit_NormalXform_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_C 0
Battle_Unit_NormalXform_DL_SIZE EQU $ - Battle_Unit_NormalXform_DL
BattleFrameDescTab:                     ; [type] → compact 7-byte descriptors in #91
                DEFW GDBattleFrameDesc0, GDBattleFrameDesc1, GDBattleFrameDesc2, GDBattleFrameDesc3
BattleFrameOfsTab:                      ; [вариант] → &GD-таблицы (ofsX,ofsY)×кадры в #91
                DEFW GDBattleFrameOfs0_0, GDBattleFrameOfs0_1, GDBattleFrameOfs1_0, GDBattleFrameOfs1_1, GDBattleFrameOfs2_0, GDBattleFrameOfs2_1, GDBattleFrameOfs3_0, GDBattleFrameOfs3_1
; --- РАБОЧИЕ тик-таблицы: 21 байт ПОДРЯД (layout = набор BattleSpeedSets);
;     Battle_ApplySpeed копирует сюда набор выбранной скорости (LDIR 21) ---
BattleAnimTicks:     DEFB 6          ; BATTLE_FRAME_DELAY (120мс @ speed4)
BattleMoveTickTab:   DEFB 3, 3, 4, 4   ; тиков/кадр MOVE_MAIN (moveSpeed/8)
BattleShootTickTab:  DEFB 6, 6, 6, 6   ; тиков/кадр SHOOT (shootSpeed/len)
BattleDeathTicksTab: DEFB 42, 36, 36, 42 ; длительность смерти (len(DEATH)×тик)
BattleWinceTimTab:                      ; [type] → DEFB up_тиков, всего_тиков
                DEFB 18, 24
                DEFB 18, 30
                DEFB 12, 18
                DEFB 24, 36
BattleAtkTimTab:                        ; [type][top/front/bottom] → melee/shoot peak,total
                DEFB 36, 42, 36, 42
                DEFB 42, 54, 42, 54
                DEFB 48, 54, 48, 54
                DEFB 36, 60, 42, 48
                DEFB 36, 66, 42, 48
                DEFB 36, 66, 42, 48
                DEFB 30, 54, 30, 54
                DEFB 24, 42, 24, 42
                DEFB 24, 42, 24, 42
                DEFB 42, 72, 42, 72
                DEFB 30, 60, 30, 60
                DEFB 36, 66, 36, 66
BattleMoveVel:       DEFB 48         ; vertex-ед/тик (клетка 44px ≈ 23 тика @ speed4)
BattleMissileTick:   DEFB 2         ; тиков на точку projectile (40ms @ speed4)
BattleIdleFrameTicks: DEFB 8            ; BATTLE_IDLE_DELAY 160ms @ speed4
BattleIdleDelayMs:   DEFB 160          ; subtraction quantum for millisecond deadlines
BATTLE_SPEED_SET_LEN EQU 73
BattleIdleThreshTab:                    ; [type] → DEFB n_вариантов, порог1, порог2 (rand8)
                DEFB 3, 84, 169       ; weights 33,33,33
                DEFB 3, 51, 154       ; weights 20,40,40
                DEFB 3, 84, 169       ; weights 33,33,33
                DEFB 3, 77, 189       ; weights 30,44,25
BattleStaticSlotTab: DEFB 0, 0, 0, 0     ; слот кадра стойки
BattleCorpseSlotTab: DEFB 36, 48, 14, 53   ; слот трупа (посл. DEATH)
BATTLE_SPRITE_FLIGHT_STEP EQU 91       ; round(57 logical px * 1.6), physical px
BATTLE_COUNT_BAR_LOGICAL_W EQU 20
BATTLE_COUNT_BAR_LOGICAL_H EQU 11
BATTLE_COUNT_BAR_W EQU 32        ; TEXTBAR[10] x1.6 NEAREST
BATTLE_COUNT_BAR_H EQU 18
BATTLE_COUNT_TEXT_CX EQU 256       ; +10 logical px, FT vertex (1/16 physical px)
BATTLE_COUNT_TEXT_DY EQU 51        ; +2 logical px, FT vertex (1/16 physical px)
BATTLE_COUNT_OFS_SIDE_SIZE EQU 4   ; signed DEFW x,y
BATTLE_COUNT_OFS_TYPE_SIZE EQU 8   ; side0 then reflected side1
BattleCountBarSprite:              ; TEXTBAR[10] x1.6 [addr24,w,h]
                DEFB #EC, #12, #00, 32, 18
Battle_Count_Begin_DL:
                FT_BITMAP_TRANSFORM_A 256
                FT_BITMAP_TRANSFORM_E 256
Battle_Count_Xform_DL_SIZE EQU $ - Battle_Count_Begin_DL
                FT_BEGIN FT_BITMAPS
Battle_Count_Begin_DL_SIZE EQU $ - Battle_Count_Begin_DL
BattleCountDigitTab:                   ; smallWhite '0'-'9' ×1.6, реальные ширины [lo,mid,hi,w,h]
                DEFB #00, #0F, #00, 8, 13
                DEFB #68, #0F, #00, 5, 13
                DEFB #AC, #0F, #00, 8, 13
                DEFB #14, #10, #00, 8, 13
                DEFB #7C, #10, #00, 8, 13
                DEFB #E4, #10, #00, 8, 13
                DEFB #4C, #11, #00, 8, 13
                DEFB #B4, #11, #00, 8, 13
                DEFB #1C, #12, #00, 8, 13
                DEFB #84, #12, #00, 8, 13
BattleCountKSpr:                       ; smallWhite 'K' x1.6 [addr24,w,h]
                DEFB #2C, #15, #00, 14, 13
Battle_Count_End_DL:
                FT_END
Battle_Count_End_DL_SIZE EQU $ - Battle_Count_End_DL
BattleNoneSprite:                      ; «None» ×1.6 бел. [lo,mid,hi,w,h] (статус-палитра)
                DEFB #D8, #DB, #05, 48, 14
BATTLE_CAS_ATK_Y     EQU 8192
BATTLE_CAS_DEF_Y     EQU 9728
BATTLE_CAS_LINE_X    EQU 4224
BattleArcherMissileOfsTab:             ; corrected OpenHMM2 TOP/FRONT/BOTTOM path starts
                DEFW 256, -1459
                DEFW 410, -1331
                DEFW 256, -1050
BattleTargetCenterYTab:                ; STATIC Unit::GetCenterPoint Y relative to foot anchor
                DEFW -819, -845, -845, -819

BATTLE_UNIT_COUNT    EQU 4
BATTLE_UNIT_STATE_SIZE EQU 5            ; {тип, cell, side, count_lo, count_hi}
BattleUnitStateInit:                   ; read-only старт; Battle_Enter → BattleUnitState
                DEFB 0, 22, 0
                DEFW 40
                DEFB 1, 33, 0
                DEFW 4
                DEFB 2, 32, 1
                DEFW 15
                DEFB 3, 43, 1
                DEFW 8

BATTLE_RAMG_BASE     EQU #000000
BATTLE_PAYLOAD_BYTES EQU 1045134
BATTLE_PAYLOAD_SECTORS EQU 2042
BATTLE_BODY_SECTOR   EQU 3
BattlePakName:       DEFB "HMM2BATL.PAK", 0

; ПКМ-попап инфо отряда (Dialog::ArmyInfo): 2 композита по типу в PAK; RAM_G-адрес =
; ОБЛАСТЬ ФИНАЛЬНОГО ОКНА (не живут одновременно; при конце боя финал РЕстримится).
ARMYINFO_W           EQU 551
ARMYINFO_H           EQU 283
ARMYINFO_BYTES       EQU 155933
ARMYINFO_SECTORS     EQU 305
ArmyInfoSecTab:      DEFW 7899, 8204, 8509, 8814   ; сектор попапа по типу (в PAK)
WINDLG_SEC           EQU 365      ; сектор финала внутри payload (рестрим)
WINDLG_SECTORS       EQU 327
BATTLE_ACTION_SEC    EQU 2045      ; top/bottom attack/shoot frames
BATTLE_ACTION_SECTORS EQU 299
BATTLE_ACTION_BYTES  EQU 152806
BATTLE_ACTION_CACHE_CODE EQU 16              ; disjoint from ArmyInfo/settings/help
ARMYINFO_X           EQU 44      ; экранное лево окна (лог.640×480)
ARMYINFO_Y           EQU 98
; значения статов: value @ x+406; Hit Points Left/Shots Left по типу (#FF=нет строки):
ArmyInfoHplYTab:     DEFB 103, 119, 103, 103   ; лок.Y строки Hit Points Left
ArmyInfoShotYTab:    DEFB 255, 71, 255, 255   ; лок.Y Shots Left (255=нет)
ARMYINFO_VAL_X       EQU 406    ; лок.X значений статов
; бокс счётчика (dialog_armyinfo.cpp:64): (80,223) 125×23, число по центру, normalWhite
ARMYINFO_CNT_X       EQU 80
ARMYINFO_CNT_Y       EQU 223
ARMYINFO_CNT_W       EQU 125
ARMYINFO_CNT_H       EQU 23
; точка ног монстра (x+520/4+16, y+175); спрайт из атласа юнитов, reflect по стороне
ARMYINFO_MON_X       EQU 146
ARMYINFO_MON_Y       EQU 175
; цифры '0'-'9' динамики: антиалиас-маски FONT ×1.6 (рисовать со status_pal, transform 256):
ArmyInfoDigitTab EQU BattleEvtDigitTab ; тот же normalWhite FONT ×1.6
Battle_ArmyInfo_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_E 160
                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG
                FT_BITMAP_LAYOUT FT_PALETTED4444, 551, 283
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 881, 452
                FT_BITMAP_SIZE_H 881, 452
                FT_VERTEX2F 1126, 2508
Battle_ArmyInfo_DL_SIZE EQU $ - Battle_ArmyInfo_DL
Battle_ArmyInfo_Post_DL:              ; после окна: сброс SIZE_H (ловушка &511)
                FT_BITMAP_SIZE_H 0, 0
Battle_ArmyInfo_Post_DL_SIZE EQU $ - Battle_ArmyInfo_Post_DL
ArmyInfoMonAnchor:                    ; [type] → (ax,ay) DEFW — якорь ног монстра
                DEFW 4864, 6989
                DEFW 4864, 6989
                DEFW 4864, 6989
                DEFW 4864, 6989
Battle_AIExitBtn0_DL:               ; отжата
                FT_BITMAP_SOURCE #02C154
                FT_BITMAP_LAYOUT FT_PALETTED4444, 94, 25
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 150, 40
                FT_VERTEX2F 11801, 8166
Battle_AIExitBtn0_DL_SIZE EQU $ - Battle_AIExitBtn0_DL
Battle_AIExitBtn1_DL:               ; нажата
                FT_BITMAP_SOURCE #02CA84
                FT_BITMAP_LAYOUT FT_PALETTED4444, 94, 25
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 150, 40
                FT_VERTEX2F 11801, 8166
Battle_AIExitBtn1_DL_SIZE EQU $ - Battle_AIExitBtn1_DL
AIEXIT_X0            EQU 461     ; hit-зона кнопки EXIT (лог. 640×480)
AIEXIT_X1            EQU 555
AIEXIT_Y0            EQU 319
AIEXIT_Y1            EQU 344
ARMYINFO_CNT_CX16    EQU 4761   ; центр бокса счётчика ×16 (минус tw×8)
ARMYINFO_CNT_Y16     EQU 8374   ; верх цифр счётчика ×16
ARMYINFO_VALX16      EQU 11520  ; лево значений статов ×16
ArmyInfoHplY16Tab:   DEFW 5145, 5555, 5145, 5145   ; Y строки Hit Points Left ×16 (по типу)
ArmyInfoShotY16Tab:  DEFW 0, 4326, 0, 0   ; Y строки Shots Left ×16 (0=нет строки)

; Окно настроек боя (стрим в область финала, как ArmyInfo)
SETTINGS_SEC         EQU 9119      ; сектор композита окна в PAK
SETTINGS_SECTORS     EQU 191
SETTINGS_BYTES       EQU 97584
SETTINGS_X           EQU 159      ; экранное лево окна (лог.640×480)
SETTINGS_Y           EQU 88
Battle_Settings_DL:
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_E 160
                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG
                FT_BITMAP_LAYOUT FT_PALETTED4444, 321, 304
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 513, 486
                FT_BITMAP_SIZE_H 513, 486
                FT_VERTEX2F 4070, 2252
Battle_Settings_DL_SIZE EQU $ - Battle_Settings_DL
Battle_Settings_Post_DL:              ; сброс SIZE_H (ловушка &511)
                FT_BITMAP_SIZE_H 0, 0
Battle_Settings_Post_DL_SIZE EQU $ - Battle_Settings_Post_DL
Battle_SetSpdIcon1_DL:              ; CSPANEL[1] (speed 5..7)
                FT_BITMAP_SOURCE #056B00
                FT_BITMAP_LAYOUT FT_PALETTED4444, 65, 65
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 104, 104
                FT_VERTEX2F 4992, 3456
Battle_SetSpdIcon1_DL_SIZE EQU $ - Battle_SetSpdIcon1_DL
Battle_SetSpdIcon2_DL:              ; CSPANEL[2] (speed ≥8)
                FT_BITMAP_SOURCE #057B84
                FT_BITMAP_LAYOUT FT_PALETTED4444, 65, 65
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 104, 104
                FT_VERTEX2F 4992, 3456
Battle_SetSpdIcon2_DL_SIZE EQU $ - Battle_SetSpdIcon2_DL
Battle_SetOkay1_DL:                   ; OKAY нажата (подложка вбейкана)
                FT_BITMAP_SOURCE #058C08
                FT_BITMAP_LAYOUT FT_PALETTED4444, 95, 25
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 152, 40
                FT_VERTEX2F 6963, 8857
Battle_SetOkay1_DL_SIZE EQU $ - Battle_SetOkay1_DL
BattleSetValTab:                      ; [speed−1] → адрес24, w, h (маска «Speed: N» ×1.6)
                DEFB #50, #95, #05, 67, 18
                DEFB #08, #9A, #05, 70, 18
                DEFB #F4, #9E, #05, 70, 18
                DEFB #E0, #A3, #05, 70, 18
                DEFB #CC, #A8, #05, 70, 18
                DEFB #B8, #AD, #05, 70, 18
                DEFB #A4, #B2, #05, 70, 18
                DEFB #90, #B7, #05, 70, 18
                DEFB #7C, #BC, #05, 70, 18
                DEFB #68, #C1, #05, 75, 18
SETVAL_CX16          EQU 5811  ; центр строки значения ×16
SETVAL_Y16           EQU 5273
BTLSET_BTN_X0        EQU 0        ; кнопка Settings панели (TEXTBAR[6] @ 0,461)
BTLSET_BTN_X1        EQU 49
BTLSET_BTN_Y0        EQU 461
BTLSET_BTN_Y1        EQU 480
BTLSET_SPEED_X0      EQU 195    ; зона опции Speed (65×65)
BTLSET_SPEED_X1      EQU 260
BTLSET_SPEED_Y0      EQU 135
BTLSET_SPEED_Y1      EQU 200
BTLSET_OK_X0         EQU 272    ; зона кнопки OKAY
BTLSET_OK_X1         EQU 367
BTLSET_OK_Y0         EQU 346
BTLSET_OK_Y1         EQU 371

; ПКМ-справки: [idx] → сектор/размер в PAK; DL-фрагмент на окно (центр экрана)
BattleHelpSecTab:    DEFW 9310, 9436, 9544, 9670, 9778, 9886, 10041, 10149, 10257, 10365
BattleHelpSecN:      DEFB 126, 108, 126, 108, 108, 155, 108, 108, 108, 108
Battle_HelpPre_DL:                    ; общий пролог всех окон справок
                FT_BITMAP_TRANSFORM_A 160
                FT_BITMAP_TRANSFORM_E 160
                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG
                FT_BEGIN FT_BITMAPS
                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG
Battle_HelpPre_DL_SIZE EQU $ - Battle_HelpPre_DL
Battle_Help0_DL:                     ; LAYOUT/SIZE/VERTEX окна 0 (пролог общий)
                FT_BITMAP_LAYOUT FT_PALETTED4444, 306, 210
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 489, 336
                FT_BITMAP_SIZE_H 489, 336
                FT_VERTEX2F 4275, 3456
BATTLE_HELP_DL_SIZE EQU $ - Battle_Help0_DL   ; 4 commands, shared by all geometries
Battle_Help1_DL:                     ; LAYOUT/SIZE/VERTEX окна 1 (пролог общий)
                FT_BITMAP_LAYOUT FT_PALETTED4444, 306, 180
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 489, 288
                FT_BITMAP_SIZE_H 489, 288
                FT_VERTEX2F 4275, 3840
Battle_Help2_DL EQU Battle_Help0_DL  ; same geometry as window 0
Battle_Help3_DL EQU Battle_Help1_DL  ; same geometry as window 1
Battle_Help4_DL EQU Battle_Help1_DL  ; same geometry as window 1
Battle_Help5_DL:                     ; LAYOUT/SIZE/VERTEX окна 5 (пролог общий)
                FT_BITMAP_LAYOUT FT_PALETTED4444, 306, 258
                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, 489, 412
                FT_BITMAP_SIZE_H 489, 412
                FT_VERTEX2F 4275, 2841
Battle_Help6_DL EQU Battle_Help1_DL  ; same geometry as window 1
Battle_Help7_DL EQU Battle_Help1_DL  ; same geometry as window 1
Battle_Help8_DL EQU Battle_Help1_DL  ; same geometry as window 1
Battle_Help9_DL EQU Battle_Help1_DL  ; same geometry as window 1
BattleHelpDLTab:                      ; [idx] → DEFW ptr (размер общий)
                DEFW Battle_Help0_DL
                DEFW Battle_Help1_DL
                DEFW Battle_Help2_DL
                DEFW Battle_Help3_DL
                DEFW Battle_Help4_DL
                DEFW Battle_Help5_DL
                DEFW Battle_Help6_DL
                DEFW Battle_Help7_DL
                DEFW Battle_Help8_DL
                DEFW Battle_Help9_DL
BattleSetHelpRects:                   ; 6 × DEFW X0,X1,Y0,Y1 (окна справок 3..8)
                DEFW 195, 260, 135, 200
                DEFW 287, 352, 135, 200
                DEFW 379, 444, 135, 200
                DEFW 228, 293, 245, 310
                DEFW 346, 411, 245, 310
                DEFW 272, 367, 346, 371

                endif