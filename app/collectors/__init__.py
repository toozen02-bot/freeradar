from . import admitad, curated, epic, gamerpower, gog, software, steam, websearch

# Порядок важливий: при дублікатах лишається запис із першого (найнадійнішого) джерела.
COLLECTORS = [
    ("Epic Games API", epic.collect),
    ("Steam", steam.collect),
    ("GOG", gog.collect),
    ("GamerPower: ігри", gamerpower.collect),
    ("GamerPower: промокоди й лут", gamerpower.collect_codes),
    ("Admitad: промокоди магазинів", admitad.collect),
    ("Безкоштовні програми", software.collect),
    ("Акції магазинів і ШІ-тарифи", curated.collect),
    ("Пошук у мережі (Google News, HN, Lemmy…)", websearch.collect),
]
