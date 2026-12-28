# LastWarSim

Battle simulator for Last War: Survival, running entirely in your browser: https://mrbuds.github.io/LastWarSim/

- Your battle reports (the game's `MailContents` folder on PC) are read on your device and never sent. Visits are counted anonymously and without cookies by [GoatCounter](https://www.goatcounter.com).
- The page suggests the best teams against the three Code Bosses, the Alliance Drill bosses (Giant Sandworm, Plague Marauder, Marshal's Guard and the mutants of new servers), the Crystal Boss, the Season 5 enemies, the Doom Walker and the Zombie Invasion bosses.
- It never acts on the game.

## Source code

- `source/combat.c`: the engine that plays the battles, compiled to WebAssembly (`combat.wasm`, in `engine.zip`). The build command is at the top of the file.
- `source/*.py` and `source/lastwarsim/`: the Python code that prepares each battle. It is identical to the one in `engine.zip`, published without its comments.
- `engine.zip`: what the page loads, that is the compiled engine, this Python code and the data.
- `index.html`, `worker.js`, `native.js`: the page and the team search.

## License

The site and the battle engine are under the [MIT License](LICENSE). It doesn't cover the game's images, names and data, nor the libraries below, which keep their own licenses.

## Credits

- [Pyodide](https://pyodide.org) (MPL-2.0), in `pyodide/`, unmodified.
- [wasi-libc](https://github.com/WebAssembly/wasi-libc) (MIT), in the compiled battle engine.
- Fan project, not affiliated with FunFly. Game images and names belong to their owners.
