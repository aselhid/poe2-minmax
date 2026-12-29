# poe2-minmax

Ask an AI agent how to make your Path of Exile 2 character stronger. Every answer is calculated with [Path of Building](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2), not guessed. It works for every class.

> **You:** Is this ring any good? *(pastes a ring)*
>
> **Agent:** Yes, in your left ring slot: 1.08x boss damage and 1.03x effective health. You lose 12% cold resistance, and you're still at the cap.

## Start

You need git, Python 3.11 or newer, and an agent that can run commands on your computer, such as Claude Code or Codex.

1. Get the files:

   ```
   git clone https://github.com/aselhid/poe2-minmax
   ```

2. Open the folder in your agent.
3. In Path of Building, import your character, then choose Import/Export, Generate and Copy. Paste the code to your agent with "help me with this character".

The agent does the rest, including a 70 MB download the first time. It works on Mac, Linux and Windows.

## What you can ask

- Is this item better than mine?
- Where do my next 5 passive points go?
- Which supports should Spark have?
- What should I upgrade next?
- Plan a respec.
- Which uniques would help me?
- Do I run out of mana in a long fight, and how fast do I clear a pack?

## Trade

The tool never touches the trade site or the game. For things to buy, your agent gives you a search link. You open it, copy the page and paste it, and the agent ranks what's on it for your character. Automated tools on the trade site are against the [Terms of Use](https://www.pathofexile.com/legal/terms-of-use-and-privacy-policy), so please don't add one.

## How far to trust it

The numbers are Path of Building's, with the assumptions in `my/NAME/profile.toml`: which skill counts, the enemy's level, and which buffs and charges you keep up. What Path of Building doesn't know, this doesn't know either. The tool lists the stats it can't read, and your agent should tell you.

Path of Building doesn't play a fight either. The simulator does, with small files in [rules/](rules/README.md) that say what a skill spends, builds up and sets off. There are files for the main skills of popular builds of every class. Each one says where it comes from and what it leaves out. Lasting minions and Meta gems such as Cast on Critical act by themselves in it. Loops can also have dodges, hits you take and minions that die. For a skill without a file only the plain numbers count, and the result says so. Your agent can write the missing one.

Your builds and settings stay in `my/` on your computer, and git ignores that folder. Your agent does see them.

## Without an agent

```
./minmax start CODE        begin, with a Path of Building code or a file
./minmax try "Spark + Scattershot" "ring 1 mod +30 to maximum Life"
./minmax next --points 5
./minmax loot items.txt    keep, sell or scrap: items you copied in the game with Ctrl+C
./minmax help
```

On Windows, type `minmax` in place of `./minmax`.

## Contributing

Bug reports and pull requests are welcome, rules for more skills most of all. [AGENTS.md](AGENTS.md) explains how the tool is used and tested.

## Licence

[MIT](LICENSE). Path of Building and LuaJIT are also MIT. They are downloaded during setup and aren't part of this repo.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.
