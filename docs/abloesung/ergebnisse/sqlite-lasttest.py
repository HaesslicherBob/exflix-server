import sqlite3, random, time, string
random.seed(1)
c=sqlite3.connect('/tmp/bench/t.db'); c.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE item(id INTEGER PRIMARY KEY, kind TEXT, series_id INT, season INT, ep INT, title TEXT, year INT, genres TEXT, added INT, rating INT);
CREATE TABLE genre(item INT, g TEXT);
CREATE TABLE ud(profile INT, item INT, pos INT, played INT, fav INT, last INT, PRIMARY KEY(profile,item));
CREATE VIRTUAL TABLE fts USING fts5(title, tokenize='unicode61 remove_diacritics 2');
""")
words=[''.join(random.choices(string.ascii_lowercase,k=random.randint(3,9))) for _ in range(5000)]
G=['Action','Drama','Komödie','Horror','Thriller','Doku','Animation','Krimi','SciFi','Familie']
t=time.time()
rows=[];gr=[];f=[]
n=0
for i in range(24000):
    n+=1;t_=' '.join(random.choices(words,k=random.randint(1,4)))
    rows.append((n,'movie',None,None,None,t_,random.randint(1950,2026),'',random.randint(0,10**9),random.randint(0,18)))
    for g in random.sample(G,2): gr.append((n,g))
    f.append((n,t_))
sid=0
for s in range(7300):
    n+=1;sid=n;t_=' '.join(random.choices(words,k=2))
    rows.append((n,'series',None,None,None,t_,random.randint(1950,2026),'',random.randint(0,10**9),random.randint(0,18)));f.append((n,t_))
    for g in random.sample(G,2): gr.append((n,g))
    for e in range(44):
        n+=1;rows.append((n,'episode',sid,e//12+1,e%12+1,'',0,'',0,0))
c.executemany("INSERT INTO item VALUES(?,?,?,?,?,?,?,?,?,?)",rows)
c.executemany("INSERT INTO genre VALUES(?,?)",gr)
c.executemany("INSERT INTO fts(rowid,title) VALUES(?,?)",f)
c.execute("CREATE INDEX i1 ON item(kind,added DESC)");c.execute("CREATE INDEX i2 ON item(series_id,season,ep)");c.execute("CREATE INDEX i3 ON item(kind,title COLLATE NOCASE)");c.execute("CREATE INDEX g1 ON genre(g,item)")
uds=[(p,random.randint(1,n),random.randint(0,7000000),random.randint(0,1),0,random.randint(0,10**9)) for p in range(4) for _ in range(5000)]
c.executemany("INSERT OR IGNORE INTO ud VALUES(?,?,?,?,?,?)",uds);c.commit()
print("rows",n,"build s",round(time.time()-t,1))
def q(name,sql,args=()):
    t=time.perf_counter();[c.execute(sql,args).fetchall() for _ in range(20)];print(f"{name:34}{(time.perf_counter()-t)/20*1000:8.2f} ms")
q("neu hinzugefuegt top60","SELECT id FROM item WHERE kind='movie' ORDER BY added DESC LIMIT 60")
q("genre Horror, nach Jahr, Seite","SELECT i.id FROM item i JOIN genre g ON g.item=i.id WHERE g.g='Horror' AND i.kind='movie' ORDER BY i.year DESC LIMIT 60")
q("2 Genres + Jahrzehnt + Sortierung Titel","SELECT i.id FROM item i WHERE kind='movie' AND year BETWEEN 1980 AND 1989 AND id IN (SELECT item FROM genre WHERE g='Drama') AND id IN (SELECT item FROM genre WHERE g='Krimi') ORDER BY title COLLATE NOCASE LIMIT 60")
q("Volltextsuche Praefix","SELECT rowid FROM fts WHERE fts MATCH 'abc*' LIMIT 40")
q("Buchstabe A, Seite 3","SELECT id FROM item WHERE kind='movie' AND title COLLATE NOCASE >= 'a' AND title COLLATE NOCASE < 'b' ORDER BY title COLLATE NOCASE LIMIT 60 OFFSET 120")
q("Gesamtzahl Filme","SELECT count(*) FROM item WHERE kind='movie'")
q("Folgen einer Serie","SELECT id FROM item WHERE series_id=? ORDER BY season,ep",(sid,))
q("Weiterschauen Profil 1","SELECT item FROM ud WHERE profile=1 AND pos>0 AND played=0 ORDER BY last DESC LIMIT 30")
q("Zufall 300","SELECT id FROM item WHERE kind='movie' ORDER BY random() LIMIT 300")
