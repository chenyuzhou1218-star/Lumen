# CodeTools

Many small tools, each a plugin with named actions. `schema` lists them all; `schema <id>` gives one plugin's actions and fields.

1. Find the plugin that does the job. If none does, say so rather than faking it.
2. Fill in its fields. Paths are paths on this computer.
3. Run it, read `lines`, `warnings` and `table`, look at `pictures`, and tell the user what came out and where the files are.

Plugins never delete. `tidy` moves files only by a plan the user has seen. An action marked `changes` touches the user's own files: do it only when they asked for exactly that.

## Making a plugin of the user's own (自制插件)

When the user asks for a small tool that no plugin does, and asks you to make it, write it as a plugin of their own. It is the same
format as the built-in plugins; `template` in this answer is a complete working one: start from it.

1. Write ONE file, `plugin.py`, in your working folder (you are given a draft folder of its own; not the user's project).
   - `PLUGIN = Plugin(id, name, '我的插件', blurb, [Action(...)])`. id: lowercase letters, digits, - and _, not one of the plugins
     listed here. Write name, blurb, labels and messages in the language the user wrote in.
   - Each `Action(key, label, fields, function, sample=..., changes=...)`; `function(a, out)` gets the filled-in values and a folder
     for results, and returns `done(lines..., files=[...], pictures=[...png], table=[[header...], [row...]], warnings=[...])`.
     `raise Stop('words')` says what the user must fix.
   - Field kinds: text, area, number, file, folder, choice (with choices), check.
   - Every action needs a real `sample`. One that uses files gets `_setup(out)`, which makes sample files inside `out` and returns
     their paths by field key: a try refuses a sample path outside its own folder, so a try never touches the user's files.
   - An action that renames, moves or writes the user's files says `changes=True` (the window asks before it runs). Never delete:
     move or copy instead, and say what was done. Use only the standard library, Pillow (PIL) and PySide6.
   - A result is a new file with a new name: `out` may be the very folder the input is in, so never write `out / source.name`.
     A try fails when an action without changes=True changes the files it was given.
2. `maker_run tool=codetools action=plugin_try project=. file=plugin.py` loads it and runs every action on its sample. Read the
   lines, the table and the pictures; fix what is wrong (errors give the line) and try again until it all works and the result is
   what the user asked for.
   Work only in your folder. The last version of plugin.py you try is exactly what the user sees and installs: after any change,
   try it again, and never leave a test setting in it (to test other inputs, change the sample, not the defaults).
3. Then it waits on Lumen's 插件 page. Tell the user what it does and what it did with the sample; they press 装上 there to install
   it. You cannot install it, and it is not installed until they do.

To change one of the user's plugins, the file is already in your folder as `plugin.py`: change it and try it again the same way.
