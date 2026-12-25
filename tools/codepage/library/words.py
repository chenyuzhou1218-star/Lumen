"""The few words that stand in the components themselves (日期, 名字, 上一页 ...), for pages in another language. Order: en, es, fr, de, it, pt."""
LANGS = ('en', 'es', 'fr', 'de', 'it', 'pt')
WORDS = {
    '在地图上打开 ↗': ('Open in maps ↗', 'Abrir en el mapa ↗', 'Ouvrir la carte ↗', 'In der Karte öffnen ↗', 'Apri nella mappa ↗', 'Abrir no mapa ↗'),
    '翻过来看看 ↻': ('Turn it over ↻', 'Dale la vuelta ↻', 'Retourner ↻', 'Umdrehen ↻', 'Girala ↻', 'Vire ↻'),
    '上一张': ('Previous', 'Anterior', 'Précédent', 'Zurück', 'Precedente', 'Anterior'), '下一张': ('Next', 'Siguiente', 'Suivant', 'Weiter', 'Successiva', 'Seguinte'),
    '上一页': ('Previous', 'Anterior', 'Précédent', 'Zurück', 'Precedente', 'Anterior'), '下一页': ('Next', 'Siguiente', 'Suivant', 'Weiter', 'Successiva', 'Seguinte'),
    '全屏放映': ('Full screen', 'Pantalla completa', 'Plein écran', 'Vollbild', 'Schermo intero', 'Tela cheia'), '回到顶部': ('Back to top', 'Volver arriba', 'Haut de page', 'Nach oben', 'Torna su', 'Voltar ao topo'),
    '当前位置': ('You are here', 'Estás aquí', 'Vous êtes ici', 'Sie sind hier', 'Sei qui', 'Está aqui'), '拖动对比': ('Drag to compare', 'Arrastra para comparar', 'Glisser pour comparer', 'Zum Vergleichen ziehen', 'Trascina per confrontare', 'Arraste para comparar'),
    '代码仓库': ('Repository', 'Repositorio', 'Dépôt', 'Repository', 'Repository', 'Repositório'), '你的名字': ('Your name', 'Tu nombre', 'Votre nom', 'Ihr Name', 'Il tuo nome', 'O seu nome'),
    '你的邮箱': ('Your email', 'Tu correo', 'Votre e-mail', 'Ihre E-Mail', 'La tua email', 'O seu e-mail'), '想说什么': ('Your message', 'Tu mensaje', 'Votre message', 'Ihre Nachricht', 'Il tuo messaggio', 'A sua mensagem'),
    '想说的话': ('Your message', 'Tu mensaje', 'Votre message', 'Ihre Nachricht', 'Il tuo messaggio', 'A sua mensagem'), '日期写错了': ('Wrong date', 'Fecha incorrecta', 'Date incorrecte', 'Falsches Datum', 'Data errata', 'Data errada'),
    '选这个': ('Choose this', 'Elegir', 'Choisir', 'Auswählen', 'Scegli', 'Escolher'), '找到 ': ('Found ', 'Encontrados ', 'Trouvés ', 'Gefunden ', 'Trovati ', 'Encontrados '), ' 处': ('', '', '', '', '', ''),
    '人数': ('Guests', 'Personas', 'Personnes', 'Personen', 'Persone', 'Pessoas'), '内容': ('Message', 'Mensaje', 'Message', 'Nachricht', 'Messaggio', 'Mensagem'), '分享': ('Share', 'Compartir', 'Partager', 'Teilen', 'Condividi', 'Partilhar'),
    '名字': ('Name', 'Nombre', 'Nom', 'Name', 'Nome', 'Nome'), '城市': ('City', 'Ciudad', 'Ville', 'Stadt', 'Città', 'Cidade'), '密码': ('Password', 'Contraseña', 'Mot de passe', 'Passwort', 'Password', 'Senha'),
    '日期': ('Date', 'Fecha', 'Date', 'Datum', 'Data', 'Data'), '时间': ('Time', 'Hora', 'Heure', 'Uhrzeit', 'Ora', 'Hora'), '电话': ('Phone', 'Teléfono', 'Téléphone', 'Telefon', 'Telefono', 'Telefone'),
    '看看': ('View', 'Ver', 'Voir', 'Ansehen', 'Vedi', 'Ver'), '联系': ('Contact', 'Contacto', 'Contact', 'Kontakt', 'Contatti', 'Contacto'), '邮件': ('Email', 'Correo', 'E-mail', 'E-Mail', 'Email', 'E-mail'),
    '邮箱': ('Email', 'Correo', 'E-mail', 'E-Mail', 'Email', 'E-mail'), '阅读': ('Read', 'Leer', 'Lire', 'Lesen', 'Leggi', 'Ler'), '第 ': ('Step ', 'Paso ', 'Étape ', 'Schritt ', 'Passo ', 'Passo '), ' 步': ('', '', '', '', '', ''),
    ' 天 ': (' d ', ' d ', ' j ', ' T ', ' g ', ' d '), ' 时 ': (' h ', ' h ', ' h ', ' Std ', ' h ', ' h '), ' 分 ': (' min ', ' min ', ' min ', ' Min ', ' min ', ' min '), ' 秒': (' s', ' s', ' s', ' s', ' s', ' s'),
}
