; Самостоятельный FAT32 Driver, API #4000. Публичный контракт Loader_* сохранён.
; #92: код FAT32; #93: рабочая память и SDZC; #A0: этот адаптер.
; Входы вызываются в #C000. Перед обращением к драйверу адаптер отображает себя
; также в #8000, переносит стек в #BFF0 и освобождает окна #0000/#4000/#C000.
; FMADDR отключён на всё время работы FAT32: его буфер #0000..#1FFF пересекает
; аппаратные регистры #0400. Выход восстанавливает страницы и FMADDR игры.
; Игра работает с DI; драйвер не включает прерывания. Запись на SD запрещена
; таблицей обработчиков: этот загрузчик обслуживает только чтение PAK.

                INCLUDE "../ThirdParty/FAT32/include/fat32.inc"
FAT_CODE_PAGE   EQU #92
FAT_WORK_PAGE   EQU #93
FAT_ALIAS       EQU #4000
FAT_DIR_MAX     EQU 96

sd_init:
                XOR A
                JR Fat_HighEnter
RawPak_Mount:
                LD A,1
                JR Fat_HighEnter
RawPak_OpenFile:
                ; Имя надо скопировать ДО переключения slot1/slot2.
                XOR A
                LD (Fat_FileOpen+FAT_ALIAS),A
                LD DE,Fat_Name+FAT_ALIAS+1
                LD B,255
.copy:          LD A,(HL)
                LD (DE),A
                INC HL
                INC DE
                OR A
                JR Z,.ready
                DJNZ .copy
                XOR A
                RET                             ; CF=0, слишком длинное имя
.ready:         LD A,2
                JR Fat_HighEnter
RawPak_ReadSectors:
                LD (Fat_DstOff+FAT_ALIAS),HL
                LD A,C
                LD (Fat_DstPage+FAT_ALIAS),A
                LD A,B
                OR A
                RET Z
                LD (Fat_Count+FAT_ALIAS),A
                LD A,3
Fat_HighEnter:
                LD (Fat_Operation+FAT_ALIAS),A
                LD (Fat_SavedSP+FAT_ALIAS),SP
                GetPage0
                LD (Fat_Page0+FAT_ALIAS),A
                GetPage1
                LD (Fat_Page1+FAT_ALIAS),A
                LD A,HMM2_LOADER_PAGE
                SetPage2_A
                JP Fat_Enter

                ; Физически продолжение лежит в той же странице #A0.
                DISP $-FAT_ALIAS
Fat_Enter:
                LD SP,#BFF0
                XOR A
                LD BC,FMADDR
                OUT (C),A
                LD A,FAT_WORK_PAGE
                LD BC,PAGE0
                OUT (C),A
                LD A,FAT_CODE_PAGE
                INC B
                OUT (C),A
                LD A,RAWPAK_BUF_PAGE
                LD B,HIGH PAGE3
                OUT (C),A
                XOR A
                LD (Fat_IOError),A
                LD A,(Fat_Operation)
                OR A
                CALL Z,Fat_Init
                LD A,(Fat_Operation)
                DEC A
                CALL Z,Fat_Mount
                LD A,(Fat_Operation)
                CP 2
                CALL Z,Fat_Open
                LD A,(Fat_Operation)
                CP 3
                CALL Z,Fat_Read
                ; Ошибка обмена с картой: следующий Loader_Init/Mount выполнят
                ; полную инициализацию, а не вернут сохранённое состояние.
                LD A,(Fat_IOError)
                OR A
                JR Z,.ioOk
                LD A,1
                LD (Fat_NeedInit),A
.ioOk:
                ; Результат отдельно от AF: выбор ветки меняет флаги.
                LD A,(Fat_Result)
                OR A
                JR Z,.restore
                SCF
.restore:       PUSH AF
                LD A,(Fat_Page0)
                LD BC,PAGE0
                OUT (C),A
                LD A,(Fat_Page1)
                INC B
                OUT (C),A
                LD A,HMM2_LOADER_PAGE
                LD B,HIGH PAGE3
                OUT (C),A
                LD A,FM_EN
                LD B,HIGH FMADDR
                OUT (C),A
                POP AF
                LD SP,(Fat_SavedSP)
                ; RET уходит в резидентный Loader_Leave, который возвращает
                ; slot2=Core+1 и исходный slot3. Стек снова доступен в slot1.
                RET

; Карта инициализируется один раз за сеанс игры: CMD0/ACMD41 и поиск
; /Games/HMM2 на каждой смене сцены давали паузу при каждой загрузке.
; Полная инициализация повторяется только после ошибки обмена (Fat_NeedInit).
Fat_Init:
                XOR A
                LD (Fat_FileOpen),A             ; как и прежде: после Init файл не открыт
                LD A,(Fat_NeedInit)
                OR A
                JR NZ,.full
                LD A,(Fat_Ready)
                OR A
                JR Z,.full
                LD (Fat_Result),A               ; A=1: карта уже готова
                RET
.full:          XOR A
                LD (Fat_NeedInit),A
                LD (Fat_Ready),A
                LD (Fat_Mounted),A
                LD (Fat_FileOpen),A
                LD (Fat_DirCached),A
                LD (Fat_Result),A
                LD HL,(#3900)
                LD (Fat_DeviceInit+1),HL
                LD HL,(#3902)
                LD (Fat_DeviceRead+1),HL
                LD HL,Fat_DeviceTable
                CALL FAT32_BIND
                CALL FAT32_DEVICE_INIT
                RET NZ
                LD A,1
                LD (Fat_Ready),A
                LD (Fat_Result),A
                RET
Fat_Mount:
                XOR A
                LD (Fat_Result),A
                LD (Fat_FileOpen),A
                LD A,(Fat_NeedInit)
                OR A
                JR NZ,.full
                LD A,(Fat_Mounted)
                OR A
                JR Z,.full
                LD (Fat_Result),A               ; A=1: раздел уже смонтирован
                RET
.full:          XOR A
                LD (Fat_Mounted),A
                LD A,(Fat_Ready)
                OR A
                RET Z
                CALL FAT32_MOUNT
                RET NZ
                LD A,1
                LD (Fat_Mounted),A
                LD (Fat_Result),A
                RET

; FIND принимает [0,имя,0] для обычного файла и [#10,имя,0] для каталога.
; Сначала используем найденный ранее каталог, затем /Games/HMM2, затем DFS,
; как прежний загрузчик. Переполнение очереди и ошибки карты дают отказ.
Fat_Open:
                XOR A
                LD (Fat_Result),A
                LD (Fat_FileOpen),A
                LD A,(Fat_Mounted)
                OR A
                RET Z
                LD A,(Fat_DirCached)
                OR A
                JR Z,.standard
                LD HL,Fat_Directory
                CALL FAT32_SET_DIR_CLUSTER
                CALL Fat_Find
                RET C
                JP NZ,Fat_Found
.standard:      CALL FAT32_SET_ROOT
                LD HL,Fat_GamesName
                CALL FAT32_FIND
                RET C
                JR Z,.search
                CALL FAT32_SET_DIR
                RET NZ
                LD HL,Fat_HmmName
                CALL FAT32_FIND
                RET C
                JR Z,.search
                CALL FAT32_SET_DIR
                RET NZ
                CALL Fat_Find
                RET C
                JP NZ,Fat_Found
.search:        LD HL,0
                LD (Fat_Queue),HL
                LD (Fat_Queue+2),HL
                LD A,1
                LD (Fat_Queued),A
                LD HL,4096                     ; предел обхода повреждённого дерева
                LD (Fat_DirBudget),HL
.nextDir:       LD A,(Fat_Queued)
                OR A
                RET Z
                DEC A
                LD (Fat_Queued),A
                LD L,A
                LD H,0
                ADD HL,HL
                ADD HL,HL
                LD DE,Fat_Queue
                ADD HL,DE
                CALL FAT32_SET_DIR_CLUSTER
                CALL Fat_Find
                RET C
                JP NZ,Fat_Found
                ; FIND меняет файловый поток. Сброс итератора каталога.
                LD DE,Fat_CurrentDir
                CALL FAT32_GET_DIR_CLUSTER
                LD HL,Fat_CurrentDir
                CALL FAT32_SET_DIR_CLUSTER
.entry:         LD DE,Fat_Entry
                CALL FAT32_NEXT_ENTRY
                LD B,A
                LD A,(Fat_IOError)
                OR A
                RET NZ
                LD A,B
                CP 1                            ; только A=1 означает готовую запись
                JR NZ,.nextDir                  ; 0 / #0F — конец каталога
                LD A,(Fat_Entry+12)             ; 0=каталог, #10=файл
                OR A
                JR NZ,.entry
                LD A,(Fat_Entry+13)
                CP '.'
                JR Z,.entry                    ; пропускаем . и ..
                LD HL,(Fat_DirBudget)
                DEC HL
                LD (Fat_DirBudget),HL
                LD A,H
                OR L
                RET Z
                LD A,(Fat_Queued)
                CP FAT_DIR_MAX
                RET NC
                LD L,A
                LD H,0
                INC A
                LD (Fat_Queued),A
                ADD HL,HL
                ADD HL,HL
                LD DE,Fat_Queue
                ADD HL,DE
                EX DE,HL
                LD HL,Fat_Entry
                LD BC,4
                LDIR
                JR .entry
Fat_Find:
                LD HL,Fat_Name
                JP FAT32_FIND
Fat_Found:
                ; Все PAK состоят из целых секторов. 16-битный секторный API
                ; ограничивает один PAK 32 МиБ; проверяем размер до чтения.
                LD A,L
                OR A
                RET NZ
                BIT 0,H
                RET NZ
                LD A,D
                CP 2
                RET NC
                LD L,H
                LD H,E
                SRL D
                RR H
                RR L                            ; (DE:HL исходного размера) /512
                LD (Fat_FileSectors),HL
                LD A,H
                OR L
                RET Z
                LD DE,Fat_Directory
                CALL FAT32_GET_DIR_CLUSTER
                CALL FAT32_OPEN
                RET NZ
                LD HL,0
                LD (Fat_LogCur),HL
                LD (Fat_StreamCur),HL
                LD A,1
                LD (Fat_FileOpen),A
                LD (Fat_DirCached),A
                LD (Fat_Result),A
                RET

; Синхронное чтение: реальное положение потока хранится отдельно от LogCur,
; который Loader_SeekSector вправе менять без обращения к карте.
Fat_Read:
                LD A,1
                LD (Fat_Result),A               ; CF=1 при любой ошибке чтения
                LD A,(Fat_FileOpen)
                OR A
                RET Z
                LD HL,(Fat_DstOff)
                LD A,L
                OR A
                RET NZ
                BIT 0,H
                RET NZ
                LD A,H
                CP #40
                RET NC
                LD HL,(Fat_LogCur)
                LD A,(Fat_Count)
                LD E,A
                LD D,0
                ADD HL,DE
                RET C
                LD DE,(Fat_FileSectors)
                OR A
                SBC HL,DE
                JR Z,.rangeOk
                RET NC
.rangeOk:       LD HL,(Fat_LogCur)
                LD DE,(Fat_StreamCur)
                OR A
                SBC HL,DE
                JR NC,.skip
                CALL FAT32_OPEN
                RET NZ
                LD HL,0
                LD (Fat_StreamCur),HL
                LD HL,(Fat_LogCur)
.skip:          LD A,H
                OR L
                JR Z,.read
                LD B,255
                LD A,H
                OR A
                JR NZ,.skipChunk
                LD B,L
.skipChunk:     PUSH HL
                PUSH BC
                LD HL,#C000
                CALL FAT32_SKIP_SECTORS          ; FAT обходится без чтения данных
                POP BC
                POP HL
                RET C
                OR A
                RET NZ                          ; EOF до нужного сектора — отказ
                LD E,B
                LD D,0
                OR A
                SBC HL,DE
                PUSH HL
                LD HL,(Fat_StreamCur)
                ADD HL,DE
                LD (Fat_StreamCur),HL
                POP HL
                JR .skip
.read:          LD A,(Fat_DstPage)
                ; Не позволяем входному диапазону затереть сам загрузчик.
                CP FAT_CODE_PAGE
                RET Z
                CP FAT_WORK_PAGE
                RET Z
                CP HMM2_LOADER_PAGE
                RET Z
                LD BC,PAGE3
                OUT (C),A
                LD HL,(Fat_DstOff)
                LD A,H
                OR #C0
                LD H,A
                LD DE,512
                ADD HL,DE
                LD (Fat_ExpectedEnd),HL
                OR A
                SBC HL,DE
                LD B,1
                CALL FAT32_READ
                JR C,.broken
                ; A=#0F допустим лишь после реально прочитанного сектора.
                LD DE,(Fat_ExpectedEnd)
                OR A
                SBC HL,DE
                JR NZ,.broken
                LD HL,(Fat_LogCur)
                INC HL
                LD (Fat_LogCur),HL
                LD (Fat_StreamCur),HL
                LD HL,(Fat_DstOff)
                INC H
                INC H
                BIT 6,H
                JR Z,.samePage
                RES 6,H
                LD A,(Fat_DstPage)
                INC A
                LD (Fat_DstPage),A
.samePage:      LD (Fat_DstOff),HL
                LD HL,Fat_Count
                DEC (HL)
                JR NZ,.read
                XOR A
                LD (Fat_Result),A
                RET
.broken:        XOR A
                LD (Fat_FileOpen),A             ; исключаем продолжение битого потока
                RET

Fat_DeviceInit: JP 0                             ; SDZC init из таблицы #3900
Fat_DeviceRead: CALL 0                           ; SDZC read512 из той же сборки
                OR A
                RET Z
                LD (Fat_IOError),A
                RET
Fat_DeviceWrite:
                LD A,FAT32_UNSUPPORTED
                OR A
                RET
Fat_DeviceSync: XOR A
                RET
Fat_DeviceTable: DW Fat_DeviceInit,Fat_DeviceRead,Fat_DeviceWrite,Fat_DeviceSync
Fat_GamesName:  DB #10,"Games",0
Fat_HmmName:    DB #10,"HMM2",0
Fat_Operation:  DB 0
Fat_Result:     DB 0
Fat_Ready:      DB 0
Fat_Mounted:    DB 0
Fat_FileOpen:   DB 0
Fat_DirCached:  DB 0
Fat_IOError:    DB 0
Fat_NeedInit:   DB 0
Fat_Page0:      DB 0
Fat_Page1:      DB 0
Fat_SavedSP:    DW 0
Fat_LogCur:     DW 0
RawPak_LogCur  EQU Fat_LogCur+FAT_ALIAS
Fat_StreamCur: DW 0
Fat_FileSectors: DW 0
Fat_DstOff:     DW 0
Fat_DstPage:    DB 0
Fat_Count:      DB 0
Fat_ExpectedEnd: DW 0
Fat_Directory:  DS 4
Fat_CurrentDir: DS 4
Fat_Queued:     DB 0
Fat_DirBudget:  DW 0
Fat_Queue:      DS FAT_DIR_MAX*4
Fat_Entry:      DS 13+256
Fat_Name:       DB 0
                DS 256
                ASSERT $ < #BC00                 ; не менее 1 КиБ для стека FAT32
                ENT
