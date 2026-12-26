# LastWarSim

Simulateur de combats PvE pour Last War: Survival, qui tourne entièrement dans votre navigateur : https://mrbuds.github.io/LastWarSim/

- Vos rapports de combat (dossier `MailContents` du jeu sur PC) sont lus sur votre appareil. Ils ne sont jamais envoyés. Les visites sont comptées anonymement et sans cookies par [GoatCounter](https://www.goatcounter.com).
- La page propose les meilleures équipes contre les trois Code Boss, le Grand Ver des Sables, le Boss Cristal, les ennemis de la saison 5, le Marcheur du Destin et les boss de l’Invasion de Zombies.
- Elle n'agit jamais sur le jeu.

*PvE battle simulator for Last War: Survival, running entirely in your browser. Your battle reports are read on your device and never sent. Visits are counted anonymously and without cookies by GoatCounter. The page never acts on the game.*

## Code source / Source code

- `source/combat.c` : le moteur qui joue les combats, compilé en WebAssembly (`combat.wasm`, dans `engine.zip`). La commande de compilation est en tête du fichier. / The engine that plays the battles, compiled to WebAssembly; the build command is at the top of the file.
- `engine.zip` : le code Python qui prépare chaque combat, et les données. / The Python code that prepares each battle, and the data.
- `index.html`, `worker.js`, `native.js` : la page et la recherche d'équipes. / The page and the team search.

## Licence / License

Le site et le moteur de combat sont sous [licence MIT](LICENSE). Elle ne couvre pas les images, les noms et les données du jeu, ni les bibliothèques ci-dessous, qui gardent leur propre licence.

*The site and the battle engine are under the [MIT License](LICENSE). It doesn't cover the game's images, names and data, nor the libraries below, which keep their own licenses.*

## Crédits / Credits

- [Pyodide](https://pyodide.org) (MPL-2.0), dans `pyodide/`, sans modification / unmodified.
- [wasi-libc](https://github.com/WebAssembly/wasi-libc) (MIT), dans le moteur de combat compilé / in the compiled battle engine.
- Projet de joueur, sans lien avec l'éditeur du jeu. Les images et les noms du jeu appartiennent à leurs propriétaires. / Fan project, not affiliated with the game's publisher. Game images and names belong to their owners.
