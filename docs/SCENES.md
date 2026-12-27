# Working on the 3D scenes

For anyone, human or AI agent, who wants to improve the scenery, people or camera work. You don't need to touch the rest of the app.

## Files

| File in `src/hogstudio/web/three/` | Holds |
|---|---|
| `scenes3d.js` | `Place` (sky, ground, lamps, trees, weather), thirteen places, and `Stage`, which draws a frame and picks the camera shot |
| `places3d.js` | the other seventeen places |
| `models3d.js` | people and animals from the model files: which file each outfit uses, colours, capes, hoods, animations |
| `cast3d.js` | creatures and objects built in code, where everyone stands, and simple stand-in people for when the models can't load |
| `worker.js` | asks the app for work and sends frames back. Leave it as it is |

## What a scene receives

```json
{"place": "tavern", "time": "night", "weather": "rain", "people": 2, "seed": 1234, "shot": 1,
 "doing": "talk", "mood": "tense", "tone": "grim", "show": ["map"],
 "cast": [{"name": "Dorn", "kind": "man", "outfit": "cloak", "colour": "green", "hair": "brown"}]}
```

A shot from the storyboard also has `aim` (what the camera looks at: `place`, `people`, a person's number in `cast`, a thing in `show`, or `detail`, a corner of the room chosen by the number in `corner`) and `lens` (`normal`, `close`, `low`, `high`, `behind`). `cast` entries can have `holds` (what is in their hand), `lights: "off"` leaves windows and lamps dark, and `era: "now"` gives modern ships.

After five shots of people in a row in one room, `vary` in `scenes.py` cuts away: to something the line names, to what they are watching, outside, or to a `detail`. The camera positions for those are `DETAILS` and `CORNERS` in `scenes3d.js`, so a new room can have its own.

`doing`, `mood`, `tone`, `show`, `cast` and `shot` can be missing. `tone` is the whole book's look and `mood` tints one scene; both are applied in the last drawing pass. The allowed values are the lists in `src/hogstudio/scenes.py`. The AI planner can only choose from those lists, so **to add a place, creature or object, add it there too**: `ABOUT` and `_WORDS` for a place, `THINGS` plus `_named` in `director.py` for a thing. A test fails if the lists don't match.

## Rules

1. **Same input, same picture.** Everything comes from the scene, its seed and the time `t`. Use `s.r()` for chance, never `Math.random()`, `Date` or state kept from the frame before. Frames may be drawn in pieces and out of order.
2. **Move things only in `s.step((t, camera) => …)`**, where `t` is seconds since the shot began.
3. **No downloads while running, and no licence but CC0 for models.** New models go in `models/` through `packaging/build_models.mjs`, with a line in `THIRD_PARTY.md`. Keep them small: the whole folder is under 5 MB.
4. **Original designs only.** No known characters, logos or real people.
5. **Keep it light.** Aim for under about 60 ms a frame at 480×270 on a normal graphics card, and at most 7 real lights (`s.lamp` counts them).
6. **People stand near (0, 0)**, facing each other along x, and are 1.75 units tall. Keep |x| < 4.6 and z > -2.5 clear outdoors: `s.clear(x, z)` says whether a spot must stay empty, and `s.taken(x, z)` whether an object will stand there.
7. **Captions cover the bottom fifth of the picture.** Keep faces above it.
8. No flashing faster than three times a second.

## The camera

When the scene AI plans a chapter it reads it twice. The first reading chooses scenes. The second (`Director.board`) chooses a shot for every few spoken seconds: what to look at, the lens, and sometimes a cut to another place, such as what somebody sees on a screen. `steady()`, `subject()`, `who()` and `pose()` in `director.py` are plain rules that correct it. `Stage.aimed()` turns the choice into a camera position. Without the AI, the order below is used.

A place returns its views: `[from, to, look from, look to, field of view]`, each position `[x, y, z]`. The first shows the whole place, the second the people. `Stage.shot()` adds close-ups of faces and objects and puts them in order. The app changes shot about every six seconds, at the start of a spoken line, and the camera eases from `from` to `to` during the shot. `scenes.shots()` in `scenes.py` decides when to cut.

## Checking your work

```
uv run hogstudio sheet all.png                     every place
uv run hogstudio sheet cave.png --place cave       one place: each time of day, first five shots
uv run hogstudio sheet things.png --things         every creature and object
uv run --group dev pytest                        the tests
```

These need Chrome or Edge. Look at the pictures: check for black or burnt-out areas, things cutting into each other, and faces hidden behind objects.

## Styles

`style` on a shot says how it is drawn. The allowed settings and their limits are `SETTINGS` in `src/hogstudio/styles.py`, and the screen for them is `web/look.js`; a test checks that the two match.

- `people.as: "2d"` draws the figures in `people2d.js`. They use the same `cast` entries as the 3D ones. Every outfit has an entry in `WEAR` there and in `OUTFIT` in `models3d.js`. Creatures and animals are always 3D.
- `back.as: "2d"` draws the place once from a fixed camera, paints it flat (`brush` in `scenes3d.js`) and slides it behind the people. It is painted again eight times a second, so water and fire still move.
- People are on their own three.js layer, which is how they can be coloured apart from the background.
