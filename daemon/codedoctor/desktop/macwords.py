"""The words of the menu bar on a Mac (desktop/macdesk.py), in the languages of the window. They are the ones Apple's own programs
use, so they stand here together and not among the page's texts (locale/*.json)."""

from __future__ import annotations

# the words Apple's own programs have for these, language by language (the page's texts are in locale/*.json)
WORDS = {
    "file": ("文件", "File", "Fichier", "Archivo", "Ablage", "File", "Arquivo"),
    "edit": ("编辑", "Edit", "Édition", "Edición", "Bearbeiten", "Modifica", "Editar"),
    "view": ("显示", "View", "Présentation", "Visualización", "Darstellung", "Vista", "Visualizar"),
    "window": ("窗口", "Window", "Fenêtre", "Ventana", "Fenster", "Finestra", "Janela"),
    "help": ("帮助", "Help", "Aide", "Ayuda", "Hilfe", "Aiuto", "Ajuda"),
    "about": ("关于 Lumen", "About Lumen", "À propos de Lumen", "Acerca de Lumen", "Über Lumen", "Informazioni su Lumen", "Sobre o Lumen"),
    "settings": ("设置…", "Settings…", "Réglages…", "Ajustes…", "Einstellungen …", "Impostazioni…", "Ajustes…"),
    "services": ("服务", "Services", "Services", "Servicios", "Dienste", "Servizi", "Serviços"),
    "hide": ("隐藏 Lumen", "Hide Lumen", "Masquer Lumen", "Ocultar Lumen", "Lumen ausblenden", "Nascondi Lumen", "Ocultar Lumen"),
    "hide_others": ("隐藏其他", "Hide Others", "Masquer les autres", "Ocultar otros", "Andere ausblenden", "Nascondi altre", "Ocultar Outros"),
    "show_all": ("全部显示", "Show All", "Tout afficher", "Mostrar todo", "Alle einblenden", "Mostra tutte", "Mostrar Tudo"),
    "quit": ("退出 Lumen", "Quit Lumen", "Quitter Lumen", "Salir de Lumen", "Lumen beenden", "Esci da Lumen", "Encerrar Lumen"),
    "new_chat": ("新聊天", "New Chat", "Nouvelle discussion", "Nuevo chat", "Neuer Chat", "Nuova chat", "Nova conversa"),
    "new_window": ("新窗口", "New Window", "Nouvelle fenêtre", "Nueva ventana", "Neues Fenster", "Nuova finestra", "Nova Janela"),
    "search": ("搜索…", "Search…", "Rechercher…", "Buscar…", "Suchen …", "Cerca…", "Buscar…"),
    "open": ("打开文件夹…", "Open Folder…", "Ouvrir un dossier…", "Abrir carpeta…", "Ordner öffnen …", "Apri cartella…", "Abrir Pasta…"),
    "in_finder": ("在访达中显示项目", "Show Project in Finder", "Afficher le projet dans le Finder", "Mostrar el proyecto en el Finder",
                  "Projekt im Finder zeigen", "Mostra progetto nel Finder", "Mostrar Projeto no Finder"),
    "export": ("导出这个聊天…", "Export This Chat…", "Exporter cette discussion…", "Exportar este chat…", "Diesen Chat exportieren …", "Esporta questa chat…",
               "Exportar Esta Conversa…"),
    "close": ("关闭窗口", "Close Window", "Fermer la fenêtre", "Cerrar ventana", "Fenster schließen", "Chiudi finestra", "Fechar Janela"),
    "undo": ("撤销", "Undo", "Annuler", "Deshacer", "Widerrufen", "Annulla", "Desfazer"),
    "redo": ("重做", "Redo", "Rétablir", "Rehacer", "Wiederholen", "Ripristina", "Refazer"),
    "cut": ("剪切", "Cut", "Couper", "Cortar", "Ausschneiden", "Taglia", "Cortar"),
    "copy": ("拷贝", "Copy", "Copier", "Copiar", "Kopieren", "Copia", "Copiar"),
    "paste": ("粘贴", "Paste", "Coller", "Pegar", "Einsetzen", "Incolla", "Colar"),
    "selectAll": ("全选", "Select All", "Tout sélectionner", "Seleccionar todo", "Alles auswählen", "Seleziona tutto", "Selecionar Tudo"),
    "find": ("在这个聊天里查找…", "Find in This Chat…", "Rechercher dans cette discussion…", "Buscar en este chat…", "In diesem Chat suchen …",
             "Cerca in questa chat…", "Buscar Nesta Conversa…"),
    "side": ("显示或隐藏边栏", "Show or Hide Sidebar", "Afficher ou masquer la barre latérale", "Mostrar u ocultar la barra lateral", "Seitenleiste ein-/ausblenden",
             "Mostra o nascondi barra laterale", "Mostrar ou Ocultar Barra Lateral"),
    "terminal": ("终端", "Terminal", "Terminal", "Terminal", "Terminal", "Terminale", "Terminal"),
    "browser": ("浏览器", "Browser", "Navigateur", "Navegador", "Browser", "Browser", "Navegador"),
    "plugins": ("插件", "Plugins", "Plugins", "Plugins", "Plugins", "Plugin", "Plugins"),
    "bigger": ("放大文字", "Larger Text", "Agrandir le texte", "Texto más grande", "Text vergrößern", "Ingrandisci testo", "Aumentar Texto"),
    "smaller": ("缩小文字", "Smaller Text", "Réduire le texte", "Texto más pequeño", "Text verkleinern", "Riduci testo", "Diminuir Texto"),
    "minimize": ("最小化", "Minimize", "Placer dans le Dock", "Minimizar", "Im Dock ablegen", "Contrai", "Minimizar"),
    "full": ("进入或退出全屏幕", "Enter or Exit Full Screen", "Activer ou désactiver le plein écran", "Usar o salir de pantalla completa", "Vollbildmodus ein-/ausschalten",
             "Attiva o disattiva schermo intero", "Entrar ou Sair da Tela Cheia"),
    "zoom": ("缩放", "Zoom", "Réduire/agrandir", "Zoom", "Zoomen", "Ridimensiona", "Zoom"),
    "book": ("Lumen 功能手册", "Lumen Feature Book", "Guide des fonctions de Lumen", "Guía de funciones de Lumen", "Lumen-Funktionshandbuch",
             "Guida alle funzioni di Lumen", "Guia de recursos do Lumen"),
    "keys": ("快捷键一览", "Keyboard Shortcuts", "Raccourcis clavier", "Atajos de teclado", "Tastaturkurzbefehle", "Abbreviazioni da tastiera", "Atalhos de teclado"),
}
_LANGS = ("zh", "en", "fr", "es", "de", "it", "pt")
# Qt's own part of the menu under the program's name, by the English it asks for
QT = {"Services": "services", "Hide %1": "hide", "Hide Others": "hide_others", "Show All": "show_all", "Preferences…": "settings", "Preferences...": "settings",
       "Settings…": "settings", "Settings...": "settings", "Quit %1": "quit", "About %1": "about"}


def word(key: str, lang: str | None = None) -> str:
    from codedoctor.desktop import i18n

    lang = lang or i18n.language()
    if lang == "zh-TW":
        from codedoctor.desktop import zh_hant

        return zh_hant.convert(WORDS[key][0])
    return WORDS[key][_LANGS.index(lang) if lang in _LANGS else 1]
