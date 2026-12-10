-- Kursor — per la config Lua di Hyprland (0.55+).
-- Aggiungi in ~/.config/hypr/hyprland.lua.
-- (Sintassi presa dalla wiki; l'hl.on("hyprland.start") come exec-once viene
--  dai convertitori ufficiosi: se Hyprland si lamenta, controlla la wiki.)
--
-- Se avevi già le righe con "chaos-crosshair" funzionano ancora (alias), ma
-- conviene sostituirle con "kursor".
--
-- Novità: Kursor ha anche scorciatoie proprie (un tasto o un pulsante del controller per
-- ogni mirino, più Ctrl+Alt+K/N/P/S): sono nell'app. Su Linux leggono /dev/input
-- (python-evdev + gruppo "input"). Se preferisci non dare quel permesso, usa solo i bind qui sotto.

hl.on("hyprland.start", function()
  hl.exec_cmd("kursor run")
end)

hl.bind("SUPER + F8",         hl.dsp.exec_cmd("kursor toggle"))   -- mostra / nascondi
hl.bind("SUPER + F9",         hl.dsp.exec_cmd("kursor next"))     -- mirino successivo
hl.bind("SUPER + SHIFT + F9", hl.dsp.exec_cmd("kursor prev"))     -- mirino precedente
hl.bind("SUPER + F10",        hl.dsp.exec_cmd("kursor settings")) -- apri l'app
