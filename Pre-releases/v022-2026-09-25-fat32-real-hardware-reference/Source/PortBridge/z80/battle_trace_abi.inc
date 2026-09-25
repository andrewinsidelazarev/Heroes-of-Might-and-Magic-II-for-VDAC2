; HMM2 battle port bridge diagnostic ABI v1.
;
; This file defines record layout only. It deliberately does not select an
; absolute RAM address or page: the memory-map owner must allocate the transport
; buffer, and the emulator/monitor must drain it. All multi-byte values are
; little-endian. No routine in this ABI implements a game rule.

PB_ABI_VERSION                  EQU 1

PB_REC_SNAPSHOT                 EQU 1
PB_REC_ACTION                   EQU 2
PB_REC_SCENE                    EQU 3
PB_REC_TARGET_METRICS           EQU 4

; Common 16-byte record header.
PB_HDR_MAGIC_0                  EQU 0       ; 'H'
PB_HDR_MAGIC_1                  EQU 1       ; '2'
PB_HDR_MAGIC_2                  EQU 2       ; 'P'
PB_HDR_MAGIC_3                  EQU 3       ; 'B'
PB_HDR_VERSION                  EQU 4       ; u8
PB_HDR_TYPE                     EQU 5       ; u8 PB_REC_*
PB_HDR_PAYLOAD_LEN              EQU 6       ; u16
PB_HDR_SEQUENCE                 EQU 8       ; u32
PB_HDR_TURN                     EQU 12      ; u16
PB_HDR_ACTIVE_KEY               EQU 14      ; u16, 0 when no active unit
PB_HDR_SIZE                     EQU 16

; Snapshot payload header. It is followed by unit_count PB_UNIT records,
; 99 u16 canonical unit keys, 99 i16 object IDs, then graveyard entries.
PB_SNAP_RESULT_ATTACKER         EQU 0       ; u8 Battle::RESULT_* bits
PB_SNAP_RESULT_DEFENDER         EQU 1       ; u8 Battle::RESULT_* bits
PB_SNAP_UNIT_COUNT              EQU 2       ; u8
PB_SNAP_FLAGS                   EQU 3       ; u8, reserved in v1
PB_SNAP_BOARD_CELLS             EQU 4       ; u16, must be 99
PB_SNAP_OBJECT_CELLS            EQU 6       ; u16, must be 99
PB_SNAP_HEADER_SIZE             EQU 8

; Canonical unit record. Counts and HP remain 32-bit: the 8-bit target CPU is
; an implementation constraint, not permission to narrow game state.
PB_UNIT_KEY                     EQU 0       ; u16
PB_UNIT_SIDE                    EQU 2       ; u8: 0 attacker, 1 defender
PB_UNIT_SLOT                    EQU 3       ; i8: 0..4, -1 dynamic
PB_UNIT_MONSTER                 EQU 4       ; u8 canonical monster ID
PB_UNIT_FLAGS                   EQU 5       ; bit0 valid, bit1 reflected
PB_UNIT_HEAD                    EQU 6       ; i8: 0..98, -1 invalid
PB_UNIT_TAIL                    EQU 7       ; i8: 0..98, -1 narrow/invalid
PB_UNIT_COUNT                   EQU 8       ; u32
PB_UNIT_INITIAL_COUNT           EQU 12      ; u32
PB_UNIT_DEAD                    EQU 16      ; u32
PB_UNIT_HP_POOL                 EQU 20      ; u32
PB_UNIT_SHOTS                   EQU 24      ; u16
PB_UNIT_MODES                   EQU 26      ; u32 canonical Battle state bits
PB_UNIT_SIZE                    EQU 30

; Action payload. args are semantic-order signed 16-bit values. UID-bearing
; parameters are also exposed as canonical actor/target keys.
PB_ACTION_TYPE                  EQU 0       ; u8 canonical CommandType
PB_ACTION_ARG_COUNT             EQU 1       ; u8, 0..5
PB_ACTION_ACTOR_KEY             EQU 2       ; u16
PB_ACTION_TARGET_KEY            EQU 4       ; u16
PB_ACTION_ARGS                  EQU 6       ; 5 * i16
PB_ACTION_SIZE                  EQU 16

; Scene payload.
PB_SCENE_PHASE                  EQU 0       ; u8: 1 enter, 2 result, 3 exit
PB_SCENE_ID                     EQU 1       ; u8 canonical scene ID
PB_SCENE_FLAGS                  EQU 2       ; u16
PB_SCENE_SIZE                   EQU 4

; Target-only metrics payload. These are checked against hardware budgets and
; are never used to manufacture an expected game result.
PB_METRIC_Z80_TSTATES           EQU 0       ; u32 since preceding event
PB_METRIC_STACK_LOW_WATER       EQU 4       ; u16 absolute SP low-water
PB_METRIC_SPI_BYTES             EQU 6       ; u32 since preceding event
PB_METRIC_RAM_G_HIGH_WATER      EQU 10      ; u32 bytes
PB_METRIC_FT_SCANLINE_MAX       EQU 14      ; u16 FT812 clocks
PB_METRIC_FT_COMMAND_BYTES      EQU 16      ; u16
PB_METRIC_SLOT0_PAGE            EQU 18      ; u8
PB_METRIC_SLOT1_PAGE            EQU 19      ; u8
PB_METRIC_SLOT2_PAGE            EQU 20      ; u8
PB_METRIC_SLOT3_PAGE            EQU 21      ; u8
PB_METRIC_SIZE                  EQU 22
