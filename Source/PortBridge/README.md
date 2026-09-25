# HMM2 Port Bridge

Это инфраструктура переноса, а не набор Python-моделей игры.

Формат сценария v1 строгий и построчный:

```text
HMM2_BATTLE_SCENARIO 1
seed <uint64>
stream <uint64>
map_seed <uint32>
terrain <один бит Maps::Ground>
max_rounds <1..65535>
stack attacker <slot 0..4> <OpenHMM2 monster id> <uint32 count>
stack defender <slot 0..4> <OpenHMM2 monster id> <uint32 count>
```

Числа принимаются в десятичной форме или с префиксом `0x`. Комментарий начинается с `#`. Сценарий задаёт только вход; ожидаемый результат всегда вычисляет исполняемый C proof-of-work.

JSONL трассы — host-представление контракта. Z80 пишет компактные двоичные записи по `z80/battle_trace_abi.inc`; host-адаптер переводит их в те же поля без вычисления игровых правил.

`Source/Tools/port_bridge.py` исполняет production Z80 routines и сообщает первое расхождение. Быстрый функциональный режим в приватной памяти эмулятора заменяет на `RET` только загрузку render-ассетов; AI, перемещение, атака, урон, RNG, ответка, очередь ходов и результат исполняются из собранного `battle.asm`.

`target --rng-mode proof-tape` использует только помеченные C-движком значения
damage RNG, проверяя диапазон каждого настоящего вызова Z80. `--stop-after N` и
`diff --allow-prefix` дают ограниченный воспроизводимый префикс без мёртвого
цикла. `exit-probe` отдельно проверяет production-переход бой→adventure,
первый render и аппаратные high/low-water границы.

Текущие ограничения реализации перечисляются в `capabilities` Z80-трассы. Они считаются разрывами реализации, а не допустимыми отличиями от C proof-of-work.
