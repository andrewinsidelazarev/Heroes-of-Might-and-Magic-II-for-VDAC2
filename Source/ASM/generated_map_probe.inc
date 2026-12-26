; Сгенерировано Source/Tools/map_pack.py — пробы страниц карты для Adventure_LoadMap.
; Запись: DEFB страница; DEFW смещение; DEFB 4 байта содержимого.
MAP_PROBE_COUNT      EQU 166
MapProbeTable:
                DEFB #20
                DEFW #01FC
                DEFB #00, #F0, #00, #F0
                DEFB #21
                DEFW #1FFC
                DEFB #EC, #EC, #EB, #ED
                DEFB #22
                DEFW #1FFC
                DEFB #EB, #EC, #ED, #ED
                DEFB #23
                DEFW #1FFC
                DEFB #ED, #EB, #EA, #ED
                DEFB #24
                DEFW #1FFC
                DEFB #EC, #EC, #ED, #ED
                DEFB #25
                DEFW #1FFC
                DEFB #EB, #EC, #ED, #ED
                DEFB #26
                DEFW #1FFC
                DEFB #E7, #ED, #EC, #EC
                DEFB #27
                DEFW #1FFC
                DEFB #3A, #1C, #23, #23
                DEFB #28
                DEFW #1FFC
                DEFB #EA, #EB, #EC, #EC
                DEFB #29
                DEFW #1FFC
                DEFB #2A, #2D, #2B, #2B
                DEFB #2A
                DEFW #1FFC
                DEFB #ED, #ED, #EC, #EC
                DEFB #2B
                DEFW #1FFC
                DEFB #E7, #ED, #EC, #EC
                DEFB #2C
                DEFW #1FFC
                DEFB #79, #79, #7A, #79
                DEFB #2D
                DEFW #1FFC
                DEFB #2B, #29, #13, #13
                DEFB #2E
                DEFW #1FFC
                DEFB #E9, #E8, #E9, #EC
                DEFB #2F
                DEFW #1FFC
                DEFB #2F, #32, #2F, #35
                DEFB #30
                DEFW #1FFC
                DEFB #EC, #EC, #E7, #ED
                DEFB #31
                DEFW #1FFC
                DEFB #2D, #2B, #2B, #2C
                DEFB #32
                DEFW #1FFC
                DEFB #36, #33, #35, #35
                DEFB #33
                DEFW #1FFC
                DEFB #E9, #ED, #E9, #E9
                DEFB #34
                DEFW #1FFC
                DEFB #37, #37, #37, #34
                DEFB #35
                DEFW #1FFC
                DEFB #EB, #E9, #EA, #ED
                DEFB #36
                DEFW #1FFC
                DEFB #81, #3B, #3E, #3E
                DEFB #37
                DEFW #1FFC
                DEFB #ED, #EA, #EB, #EB
                DEFB #38
                DEFW #1FFC
                DEFB #37, #34, #37, #35
                DEFB #39
                DEFW #1FFC
                DEFB #34, #37, #34, #34
                DEFB #3A
                DEFW #1FFC
                DEFB #5E, #63, #66, #60
                DEFB #3B
                DEFW #1FFC
                DEFB #39, #37, #34, #37
                DEFB #3C
                DEFW #1FFC
                DEFB #E7, #ED, #EC, #EC
                DEFB #3D
                DEFW #1FFC
                DEFB #35, #36, #38, #37
                DEFB #3E
                DEFW #1FFC
                DEFB #EB, #E9, #EA, #ED
                DEFB #3F
                DEFW #1FFC
                DEFB #37, #37, #39, #37
                DEFB #40
                DEFW #1FFC
                DEFB #E8, #ED, #EC, #EC
                DEFB #41
                DEFW #1FFC
                DEFB #1E, #5E, #5D, #64
                DEFB #42
                DEFW #1FFC
                DEFB #2A, #2C, #2A, #2C
                DEFB #43
                DEFW #1FFC
                DEFB #63, #60, #63, #62
                DEFB #44
                DEFW #1FFC
                DEFB #32, #30, #30, #2E
                DEFB #45
                DEFW #1FFC
                DEFB #62, #5F, #5E, #5D
                DEFB #46
                DEFW #1FFC
                DEFB #37, #34, #37, #35
                DEFB #47
                DEFW #1FFC
                DEFB #61, #63, #63, #61
                DEFB #48
                DEFW #1FFC
                DEFB #32, #34, #34, #60
                DEFB #49
                DEFW #1FFC
                DEFB #EC, #EC, #EB, #ED
                DEFB #4A
                DEFW #1FFC
                DEFB #2F, #31, #32, #2E
                DEFB #4B
                DEFW #1FFC
                DEFB #ED, #EA, #EB, #EB
                DEFB #4C
                DEFW #1FFC
                DEFB #65, #64, #60, #64
                DEFB #4D
                DEFW #1FFC
                DEFB #2F, #30, #2F, #32
                DEFB #4E
                DEFW #1FFC
                DEFB #63, #66, #5C, #5F
                DEFB #4F
                DEFW #1FFC
                DEFB #37, #37, #39, #37
                DEFB #50
                DEFW #1FFC
                DEFB #64, #64, #65, #64
                DEFB #51
                DEFW #1FFC
                DEFB #64, #65, #66, #66
                DEFB #52
                DEFW #1FFC
                DEFB #EC, #EC, #EB, #ED
                DEFB #53
                DEFW #1FFC
                DEFB #63, #60, #63, #62
                DEFB #54
                DEFW #1FFC
                DEFB #E8, #ED, #EC, #EC
                DEFB #55
                DEFW #1FFC
                DEFB #2F, #34, #2F, #34
                DEFB #56
                DEFW #1FFC
                DEFB #EA, #EB, #EC, #EC
                DEFB #57
                DEFW #1FFC
                DEFB #64, #64, #65, #64
                DEFB #58
                DEFW #2000
                DEFB #37, #34, #34, #37
                DEFB #59
                DEFW #1FFC
                DEFB #5E, #63, #66, #60
                DEFB #5A
                DEFW #1FFC
                DEFB #62, #64, #66, #63
                DEFB #5B
                DEFW #1FFC
                DEFB #EB, #EC, #ED, #ED
                DEFB #5C
                DEFW #1FFC
                DEFB #65, #64, #60, #64
                DEFB #5D
                DEFW #1FFC
                DEFB #ED, #EA, #EB, #EB
                DEFB #5E
                DEFW #1FFC
                DEFB #2A, #2C, #2A, #2C
                DEFB #5F
                DEFW #1FFC
                DEFB #EB, #ED, #EC, #EC
                DEFB #60
                DEFW #1FFC
                DEFB #65, #64, #60, #64
                DEFB #61
                DEFW #1FFC
                DEFB #ED, #ED, #E8, #EC
                DEFB #62
                DEFW #1FFC
                DEFB #EC, #E8, #ED, #ED
                DEFB #63
                DEFW #1FFC
                DEFB #67, #64, #61, #64
                DEFB #64
                DEFW #1FFC
                DEFB #ED, #ED, #EC, #EC
                DEFB #65
                DEFW #1FFC
                DEFB #21, #E6, #24, #E6
                DEFB #66
                DEFW #1FFC
                DEFB #61, #2C, #2A, #2C
                DEFB #67
                DEFW #1FFC
                DEFB #2C, #2C, #2E, #2C
                DEFB #68
                DEFW #1FFC
                DEFB #5E, #63, #66, #60
                DEFB #69
                DEFW #1FFC
                DEFB #E9, #E8, #E9, #EC
                DEFB #6A
                DEFW #1FFC
                DEFB #62, #64, #66, #63
                DEFB #6B
                DEFW #1FFC
                DEFB #EB, #EC, #ED, #ED
                DEFB #6C
                DEFW #1FFC
                DEFB #2A, #2C, #2A, #2C
                DEFB #6D
                DEFW #1FFC
                DEFB #EC, #EC, #EB, #ED
                DEFB #6E
                DEFW #1FFC
                DEFB #2A, #2C, #2A, #2C
                DEFB #6F
                DEFW #1FFC
                DEFB #E8, #ED, #EC, #EC
                DEFB #70
                DEFW #1FFC
                DEFB #EC, #E8, #ED, #ED
                DEFB #71
                DEFW #1FFC
                DEFB #E8, #ED, #EC, #EC
                DEFB #72
                DEFW #1FFC
                DEFB #20, #F5, #30, #F6
                DEFB #73
                DEFW #2008
                DEFB #00, #00, #10, #F2
                DEFB #74
                DEFW #1FFC
                DEFB #63, #F9, #63, #F9
                DEFB #75
                DEFW #1FF8
                DEFB #83, #F3, #72, #F3
                DEFB #76
                DEFW #1FA0
                DEFB #00, #F2, #00, #00
                DEFB #77
                DEFW #1FFC
                DEFB #42, #F8, #63, #F9
                DEFB #78
                DEFW #1FFC
                DEFB #50, #F1, #94, #F5
                DEFB #79
                DEFW #1FFC
                DEFB #55, #F5, #88, #F8
                DEFB #7A
                DEFW #1FFC
                DEFB #77, #F7, #31, #F7
                DEFB #7B
                DEFW #2000
                DEFB #00, #23, #55, #60
                DEFB #7C
                DEFW #1FB8
                DEFB #00, #23, #00, #00
                DEFB #7D
                DEFW #2000
                DEFB #00, #00, #23, #00
                DEFB #7E
                DEFW #1FFC
                DEFB #23, #55, #60, #5C
                DEFB #7F
                DEFW #1FFC
                DEFB #55, #00, #00, #00
                DEFB #80
                DEFW #1FFC
                DEFB #AA, #FA, #33, #F3
                DEFB #81
                DEFW #1328
                DEFB #30, #30, #2D, #24
                DEFB #82
                DEFW #1FFC
                DEFB #2E, #2A, #29, #27
                DEFB #83
                DEFW #1FFC
                DEFB #25, #2A, #2C, #33
                DEFB #84
                DEFW #2000
                DEFB #24, #24, #24, #5F
                DEFB #85
                DEFW #1FF4
                DEFB #2B, #29, #29, #29
                DEFB #86
                DEFW #2000
                DEFB #76, #77, #76, #77
                DEFB #87
                DEFW #1FFC
                DEFB #2B, #28, #2E, #33
                DEFB #88
                DEFW #1FFC
                DEFB #1B, #91, #94, #93
                DEFB #89
                DEFW #1FFC
                DEFB #31, #33, #33, #33
                DEFB #8A
                DEFW #2000
                DEFB #00, #00, #00, #24
                DEFB #8B
                DEFW #3880
                DEFB #00, #F0, #28, #F1
                DEFB #8C
                DEFW #1FFC
                DEFB #3A, #19, #14, #14
                DEFB #8D
                DEFW #1FFC
                DEFB #EC, #00, #EC, #41
                DEFB #8E
                DEFW #06C8
                DEFB #FF, #FF, #09, #00
                DEFB #8F
                DEFW #1FFC
                DEFB #33, #73, #41, #00
                DEFB #01
                DEFW #1FFC
                DEFB #00, #20, #CD, #44
                DEFB #02
                DEFW #1FFC
                DEFB #30, #68, #00, #08
                DEFB #03
                DEFW #1FFC
                DEFB #08, #37, #05, #01
                DEFB #04
                DEFW #1FFC
                DEFB #08, #0E, #00, #08
                DEFB #07
                DEFW #1FFC
                DEFB #BC, #53, #04, #01
                DEFB #08
                DEFW #1FFC
                DEFB #34, #68, #00, #08
                DEFB #09
                DEFW #1FFC
                DEFB #20, #80, #30, #07
                DEFB #0A
                DEFW #1FFC
                DEFB #88, #2F, #05, #01
                DEFB #0B
                DEFW #1FFC
                DEFB #20, #80, #30, #07
                DEFB #0C
                DEFW #1FFC
                DEFB #1F, #80, #30, #07
                DEFB #0D
                DEFW #1FFC
                DEFB #1A, #0B, #33, #53
                DEFB #0E
                DEFW #1FFC
                DEFB #32, #68, #00, #08
                DEFB #0F
                DEFW #1FFC
                DEFB #B4, #6F, #06, #01
                DEFB #15
                DEFW #1FFC
                DEFB #19, #80, #30, #07
                DEFB #16
                DEFW #1FFC
                DEFB #66, #96, #66, #56
                DEFB #17
                DEFW #1FFC
                DEFB #99, #89, #66, #46
                DEFB #18
                DEFW #1FFC
                DEFB #20, #80, #30, #07
                DEFB #19
                DEFW #1FFC
                DEFB #1D, #44, #30, #07
                DEFB #1A
                DEFW #1FFC
                DEFB #33, #95, #26, #42
                DEFB #1B
                DEFW #1FFC
                DEFB #32, #68, #00, #08
                DEFB #1C
                DEFW #1FFC
                DEFB #30, #68, #00, #08
                DEFB #1D
                DEFW #1FFC
                DEFB #CC, #16, #00, #50
                DEFB #1E
                DEFW #1FFC
                DEFB #99, #8B, #26, #42
                DEFB #1F
                DEFW #1FFC
                DEFB #66, #16, #CD, #44
                DEFB #96
                DEFW #1FFC
                DEFB #20, #80, #30, #07
                DEFB #97
                DEFW #1FFC
                DEFB #0E, #38, #30, #07
                DEFB #98
                DEFW #1FFC
                DEFB #1A, #80, #30, #07
                DEFB #99
                DEFW #1FFC
                DEFB #33, #80, #99, #51
                DEFB #9A
                DEFW #1FFC
                DEFB #E0, #4F, #04, #01
                DEFB #9B
                DEFW #1FFC
                DEFB #1A, #54, #00, #08
                DEFB #9C
                DEFW #09EC
                DEFB #08, #00, #00, #0B
                DEFB #C4
                DEFW #1FFC
                DEFB #00, #40, #71, #00
                DEFB #AB
                DEFW #2084
                DEFB #00, #F0, #00, #F0
                DEFB #AC
                DEFW #2084
                DEFB #00, #F0, #00, #F0
                DEFB #AD
                DEFW #20E0
                DEFB #00, #00, #00, #F0
                DEFB #AE
                DEFW #2084
                DEFB #00, #F0, #00, #F0
                DEFB #AF
                DEFW #2148
                DEFB #00, #00, #00, #F0
                DEFB #B0
                DEFW #21A8
                DEFB #00, #F0, #00, #F0
                DEFB #B1
                DEFW #214C
                DEFB #00, #F0, #00, #F0
                DEFB #B2
                DEFW #2148
                DEFB #00, #F0, #00, #F0
                DEFB #B3
                DEFW #21AC
                DEFB #00, #00, #00, #F0
                DEFB #B4
                DEFW #21A8
                DEFB #00, #00, #00, #F0
                DEFB #B5
                DEFW #2204
                DEFB #00, #00, #00, #F0
                DEFB #B6
                DEFW #21AC
                DEFB #00, #F0, #00, #F0
                DEFB #B7
                DEFW #2154
                DEFB #00, #F0, #00, #F0
                DEFB #B8
                DEFW #2208
                DEFB #00, #00, #00, #F0
                DEFB #B9
                DEFW #226C
                DEFB #00, #00, #00, #F0
                DEFB #BA
                DEFW #21B0
                DEFB #00, #00, #00, #F0
                DEFB #BB
                DEFW #2210
                DEFB #00, #F0, #00, #F0
                DEFB #BC
                DEFW #21B0
                DEFB #00, #00, #00, #F0
                DEFB #BD
                DEFW #226C
                DEFB #00, #00, #00, #F0
                DEFB #BE
                DEFW #21B0
                DEFB #00, #00, #00, #F0
                DEFB #BF
                DEFW #2004
                DEFB #23, #1F, #23, #23
                DEFB #C0
                DEFW #0E94
                DEFB #00, #00, #00, #29
