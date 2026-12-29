# Rules for the simulator

Path of Building knows how hard a skill hits, how fast it is and what it costs. It doesn't know that a skill eats a Power Charge, that a buff runs out, or that five hits are needed before the big one. That is what these files are for. `./minmax sim` plays your skills in order, second by second, and reads them.

One file per skill, named after the skill: `Wing Blast` is `wing-blast.toml`. Your own files go in `my/rules/`. They go before the files here and survive updates.

## How to write one

1. `./minmax rules "Skill Name"` prints what Path of Building knows: the gem's text, its parts and all its numbers by name.
2. Look the skill up on poe2db.tw or the wiki. Write down only what a page says or what somebody saw in the game.
3. Write `my/rules/skill-name.toml`.
4. `./minmax rules --check` refuses unknown fields, a missing source, and names that Path of Building doesn't know.
5. `./minmax sim --timeline` shows one fight step by step. Read it: does it do what the game does?

A skill that only hits needs no file. Leave out what you don't know and say so in `note`.

## An example

```toml
skill = "Rend"
source = "https://poe2db.tw/us/Rend"        # a page, or "hovered the gem in game"
confidence = "looked up"                    # or "checked in game", or "worked out by hand"

[[spends]]                                  # uses 1 Power Charge if there is one and the buff isn't running
counter = "Power Charge"
amount = 1
if = "no Rend"

[buff]                                      # and that starts the buff
name = "Rend"
if_spent = "Power Charge"
seconds = "Duration"
lines = ["Gain {wyvern_devour_base_all_damage_%_to_gain_as_lightning}% of Damage as Extra Lightning Damage"]

[area]                                      # for wave clearing
shape = "circle"
at = "front"
radius = 20
grows = true
```

## Values

A value is a number or a formula: names from `./minmax rules "Skill Name"` or Path of Building results such as `Duration`, `Cooldown` and `ProjectileCount`, with `+ - * /` and spaces around them, read from left to right. `"base_skill_effect_duration / 1000"` turns milliseconds into seconds. Use the names where you can, so the rule stays right at every gem level. `lines` are texts that Path of Building can read, with formulas in `{ }`.

Conditions (`if`): `Power Charge` (at least one), `5 Combo`, `full Rage`, `no Power Charge`, a buff (`Rend`, `no Rend`), `ready`, `stunned`, `not stunned`, `primed`, `frozen`, `shocked`, `ignited`, `electrocuted`, `pack` (more than one enemy). A step in a loop with `waves = true` can also say `once per pack`.

## Fields

| Field | What it means |
|---|---|
| `needs` | `{ "Power Charge" = 1 }`: can't be used without |
| `[[spends]]` | `counter`, `amount` (a value or `"all"`), `if`. When it was paid, this use can have another `part`, extra `lines`, or `pob` settings (`"spent"` stands for the amount) |
| `[[gives]]` | `counter`, `amount`, `chance` (0 to 1), `if`, and `when`: use, hit, crit, stun, kill, ignite, shock, freeze, spend, end (a buff ran out), excess (a counter gained more than fits). `after` = seconds until it arrives, `every` = at most once per so many seconds. `per` multiplies by something that was just spent, or by `power`, the Monster Power of the enemy. `from` says whose event counts: own, attacks, melee, spells, other melee, other attacks, any, or a list of skills |
| `[counter.NAME]` | a counter only this skill has: `max`, `seconds`, `start`, `every`, `pause`, `loss`, `regen`, `blocked_by`. Those that skills share are in `_counters.toml` |
| `[[part]]` | which part of the skill is used: the first whose `if` holds. `area` is how many times larger its area is |
| `[[combo]]` | parts in a fixed order: `part`, `uses`, `hits` |
| `[buff]` | `name`, `seconds`, `lines`, `pob`. `per` = seconds for each of a spent counter, `if_spent` = only when that was paid, `longer` = PoB leaves the duration support out, `life_loss` = % of life per second, `always` = never runs out, `uses` = gone after so many uses of skills in `from`, `if` = only starts when this holds |
| `[channel]` | `spends` one of a counter `every` so many seconds, and deals the damage of `part` meanwhile. `start` = seconds before the damage begins |
| `[lasts]` | keeps working after the use, such as a totem or burning ground: `seconds`, `limit` at the same time, `damage` (`TotalDPS`, `TotalDot` or `minion`), or `rate` = hits per second. `hit_too` = the use itself also hits, `part` = which part. With `on = "hit"` it answers hits of the skills in `from` instead, at most once per `every` seconds and `times` in all. `debuff = true` puts it on the enemy: uses don't add up, the strongest counts |
| `[spreads]` | a `debuff` jumps to enemies within `radius` when its enemy dies, `more` stronger each time (0.5 = half as much again) up to `most`, and takes the debuffs of the skills in `carries` along |
| `[summons]` | `count` minions for `seconds`, up to the limit PoB gives. `"spent"` is what was just paid, such as corpses. Lasting minions such as skeletons need no rule |
| `[arms]` | for packs: when an enemy dies (`when = "kill"`) and `if` holds, the next `hits` enemies hit by a skill in `from` are also struck by `part`. This is how Heralds work |
| `[trigger]` | goes off by itself and free, `when` something happens (`from`, `chance`, `every` so many seconds), or when a counter is `full` |
| `[[extra]]` | another part that hits along with a use (`when = "use"`) or on a Heavy Stun (`"stun"`): `part`, `hits`, `if`, `chance`, `after` (seconds until it lands) and its own `area` |
| `heals` | Life that a use gives back |
| `stuns_primed` | stuns an enemy that is Primed for Stun |
| `time`, `hits`, `reach` | seconds a use takes, hits per use on one enemy (`spent` is what was just paid), and how close an enemy has to be, when PoB gets them wrong |
| `[area]` | `shape` is one, circle (`at` crowd, front or you), cone, line, fan (projectiles) or bounce. Then `radius`, `angle`, `length`, `width`, `count`, `pierce`, `chain`, `first`, `jump`, `times`, `overlap`, `grows`. 10 is one metre |

`_lines.toml` has lines on items and passives, and stats of support gems, that change how a fight goes. `gives` a counter, `more` of a counter by `chance`, `ramp` (a channel deals more damage `per_second`, at most `most`), `twice` (a `chance` that a spent charge counts double) and `frozen_too` (another state that counts as Frozen).

Minions that stay, Meta gems such as Cast on Critical, Energy and what their spells cost need no rule. Path of Building has those numbers. `_fight.toml` has how enemies behave.

## Send yours back

A rule that you wrote helps the next player of that skill. Put it in `rules/` and open a pull request. The same checks run there.
