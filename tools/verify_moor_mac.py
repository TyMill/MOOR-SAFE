#!/usr/bin/env python3
"""MOOR-SAFE local read-only provenance check. Python 3.9+, standard library.
No import from the original project, no OpenFAST execution, no network.
The checks use published hashes and a frozen case list, not newly generated data.
"""
import argparse, datetime, hashlib, json, os, re, shutil, sys, zipfile
from pathlib import Path
EXE="26aa220a7f607587324ef5d3a01eb1805168b9523b5d94198505f2c84165255e"
ARCH="2cc0d00409d43b28a79916950d840da63c93797de610a9870e08c1e9fb755fa2"
CASE="5MW_OC4Semi_WSt_WavesWN"
FST=CASE+".fst"
MD="NRELOffshrBsline5MW_OC4DeepCwindSemi_MoorDyn.dat"
SEA="SeaState.dat"
BASE="results/openfast_01/"
CASES=[
['surrogate_smoke_v081', 'c00_s1', 1.5, 8.0, 3991609],
['surrogate_smoke_v081', 'c11_s2', 4.5, 14.0, 8519222],
['surrogate_remaining_v081', 'c00_s2', 1.5, 8.0, 1509696],
['surrogate_remaining_v081', 'c01_s1', 1.5, 10.0, 4672982],
['surrogate_remaining_v081', 'c01_s2', 1.5, 10.0, 3596694],
['surrogate_remaining_v081', 'c02_s1', 1.5, 12.0, 2805571],
['surrogate_remaining_v081', 'c02_s2', 1.5, 12.0, 4167880],
['surrogate_remaining_v081', 'c03_s1', 1.5, 14.0, 9335001],
['surrogate_remaining_v081', 'c03_s2', 1.5, 14.0, 5793842],
['surrogate_remaining_v081', 'c04_s1', 3.0, 8.0, 1936673],
['surrogate_remaining_v081', 'c04_s2', 3.0, 8.0, 9762989],
['surrogate_remaining_v081', 'c05_s1', 3.0, 10.0, 3513974],
['surrogate_remaining_v081', 'c05_s2', 3.0, 10.0, 2738412],
['surrogate_remaining_v081', 'c06_s1', 3.0, 12.0, 5529962],
['surrogate_remaining_v081', 'c06_s2', 3.0, 12.0, 8769439],
['surrogate_remaining_v081', 'c07_s1', 3.0, 14.0, 3254374],
['surrogate_remaining_v081', 'c07_s2', 3.0, 14.0, 6375803],
['surrogate_remaining_v081', 'c08_s1', 4.5, 8.0, 7226037],
['surrogate_remaining_v081', 'c08_s2', 4.5, 8.0, 179209],
['surrogate_remaining_v081', 'c09_s1', 4.5, 10.0, 5142312],
['surrogate_remaining_v081', 'c09_s2', 4.5, 10.0, 7990062],
['surrogate_remaining_v081', 'c10_s1', 4.5, 12.0, 4249582],
['surrogate_remaining_v081', 'c10_s2', 4.5, 12.0, 9142097],
['surrogate_remaining_v081', 'c11_s1', 4.5, 14.0, 649037],
['cal_smoke_v091', 'cal_000', 3.332425, 9.61422, 1557719418],
['cal_smoke_v091', 'cal_001', 3.593589, 11.20092, 1412506770],
['cal_rest_v091', 'cal_002', 4.284288, 8.040879, 298862360],
['cal_rest_v091', 'cal_003', 2.368572, 12.974327, 1674056166],
['cal_rest_v091', 'cal_004', 1.543714, 13.575437, 85391817],
['cal_rest_v091', 'cal_005', 2.386004, 9.27889, 1411315587],
['cal_rest_v091', 'cal_006', 2.965776, 11.254254, 442487385],
['cal_rest_v091', 'cal_007', 2.533538, 13.962489, 308515143],
['cal_rest_v091', 'cal_008', 3.038134, 12.105526, 1840227305],
['cal_rest_v091', 'cal_009', 3.726324, 8.192213, 174882950],
['cal_rest_v091', 'cal_010', 2.18381, 13.433457, 1224181493],
['cal_rest_v091', 'cal_011', 2.032671, 11.817762, 867584963],
['cal_rest_v091', 'cal_012', 2.596494, 10.130755, 996273274],
['cal_rest_v091', 'cal_013', 2.880412, 13.425941, 1528114510],
['cal_rest_v091', 'cal_014', 2.252921, 9.862455, 1736233370],
['cal_rest_v091', 'cal_015', 2.006383, 9.815711, 1139985647],
['cal_rest_v091', 'cal_016', 2.188166, 8.311138, 393019238],
['cal_rest_v091', 'cal_017', 3.274829, 11.919893, 714624513],
['cal_rest_v091', 'cal_018', 2.542144, 13.165253, 1722818417],
['cal_rest_v091', 'cal_019', 4.193037, 12.031254, 1917316179],
['cal_rest_v091', 'cal_020', 2.572391, 11.85435, 757415885],
['cal_rest_v091', 'cal_021', 4.048005, 8.341583, 1923977554],
['cal_rest_v091', 'cal_022', 2.179945, 13.812186, 474175350],
['cal_rest_v091', 'cal_023', 1.686227, 8.384199, 1619681651],
['cal_rest_v091', 'cal_024', 2.191332, 8.575156, 1794721592],
['cal_rest_v091', 'cal_025', 1.930398, 11.91417, 366000631],
['cal_rest_v091', 'cal_026', 3.891545, 9.584366, 546899425],
['cal_rest_v091', 'cal_027', 4.160695, 12.319915, 1109879816],
['cal_rest_v091', 'cal_028', 2.12941, 9.003001, 1129123698],
['cal_rest_v091', 'cal_029', 2.318714, 8.643724, 1427384579],
['cal_rest_v091', 'cal_030', 4.254307, 10.091289, 14603235],
['cal_rest_v091', 'cal_031', 1.937299, 12.454487, 16673211],
['cal_rest_v091', 'cal_032', 3.821137, 10.310322, 1470937163],
['cal_rest_v091', 'cal_033', 4.103322, 13.946893, 841038969],
['cal_rest_v091', 'cal_034', 1.684341, 9.441945, 663496140],
['cal_rest_v091', 'cal_035', 3.647586, 8.05668, 994754112],
['cal_rest_v091', 'cal_036', 1.505512, 11.451362, 1615624001],
['cal_rest_v091', 'cal_037', 3.511382, 9.928083, 1613184587],
['cal_rest_v091', 'cal_038', 3.935383, 9.45425, 1057662855],
['cal_rest_v091', 'cal_039', 3.913575, 8.29715, 1228316884],
['cal_rest_v091', 'cal_040', 4.382316, 12.283226, 1640908221],
['cal_rest_v091', 'cal_041', 2.224067, 8.697003, 1012479646],
['cal_rest_v091', 'cal_042', 2.888281, 10.02109, 804907468],
['cal_rest_v091', 'cal_043', 2.154648, 8.525336, 1914069626],
['cal_rest_v091', 'cal_044', 2.693212, 9.640327, 574289210],
['cal_rest_v091', 'cal_045', 2.35101, 8.426023, 1649707735],
['cal_rest_v091', 'cal_046', 3.707892, 8.528941, 1302207683],
['cal_rest_v091', 'cal_047', 2.986379, 9.92853, 1725735596],
['cal_rest_v091', 'cal_048', 1.86364, 8.094781, 1032337467],
['cal_rest_v091', 'cal_049', 4.476577, 13.870642, 150206060],
['cal_rest_v091', 'cal_050', 1.529811, 10.833504, 1123055834],
['cal_rest_v091', 'cal_051', 4.15717, 13.956682, 1097939732],
['cal_rest_v091', 'cal_052', 2.669884, 10.516179, 150397530],
['cal_rest_v091', 'cal_053', 2.462744, 9.908962, 605411437],
['cal_rest_v091', 'cal_054', 2.630596, 9.574828, 1077326726],
['cal_rest_v091', 'cal_055', 4.257883, 10.902051, 1031004729],
['cal_rest_v091', 'cal_056', 2.542555, 9.285264, 1575838316],
['cal_rest_v091', 'cal_057', 2.269148, 12.642786, 57365483],
['cal_rest_v091', 'cal_058', 3.556497, 8.535508, 14088624],
['cal_rest_v091', 'cal_059', 3.772595, 10.826738, 1859971273],
['test_v091', 'tes_000', 3.88193, 13.934524, 36892968],
['test_v091', 'tes_001', 4.293493, 10.57105, 812764565],
['test_v091', 'tes_002', 2.15925, 11.535183, 397688119],
['test_v091', 'tes_003', 3.391744, 11.264508, 1796012347],
['test_v091', 'tes_004', 1.589819, 8.399399, 2080619304],
['test_v091', 'tes_005', 2.824915, 13.392037, 1682045939],
['test_v091', 'tes_006', 1.935548, 12.523554, 1258878730],
['test_v091', 'tes_007', 2.881962, 11.537086, 722060192],
['test_v091', 'tes_008', 3.231908, 12.882977, 1622492392],
['test_v091', 'tes_009', 3.531223, 10.592442, 547153556],
['test_v091', 'tes_010', 2.624678, 11.294076, 1819679816],
['test_v091', 'tes_011', 4.273783, 10.308254, 357229629],
['test_v091', 'tes_012', 3.057719, 11.482984, 337097396],
['test_v091', 'tes_013', 2.915192, 13.271596, 1528581925],
['test_v091', 'tes_014', 1.646306, 10.294199, 2134889542],
['test_v091', 'tes_015', 3.047605, 8.570171, 1590959748],
['test_v091', 'tes_016', 1.513461, 10.624071, 855362829],
['test_v091', 'tes_017', 2.728491, 8.163851, 1265603320],
['test_v091', 'tes_018', 3.562218, 11.642591, 1877171047],
['test_v091', 'tes_019', 1.979417, 12.226381, 111823472],
['test_v091', 'tes_020', 2.169123, 9.950436, 412743145],
['test_v091', 'tes_021', 3.824438, 9.10218, 289996181],
['test_v091', 'tes_022', 1.816807, 11.918707, 959550097],
['test_v091', 'tes_023', 2.381521, 13.895318, 766401912],
['test_v091', 'tes_024', 1.535436, 11.872966, 928828976],
['test_v091', 'tes_025', 3.506656, 11.268733, 666675875],
['test_v091', 'tes_026', 2.430576, 11.981547, 1003654213],
['test_v091', 'tes_027', 4.249063, 8.06604, 403707112],
['test_v091', 'tes_028', 2.411246, 13.741434, 1488226912],
['test_v091', 'tes_029', 4.396973, 11.498606, 1819642246],
['test_v091', 'tes_030', 2.494759, 10.941014, 1359793779],
['test_v091', 'tes_031', 2.351179, 8.775668, 1769617537],
['test_v091', 'tes_032', 2.641045, 11.180437, 817934450],
['test_v091', 'tes_033', 4.272182, 10.318081, 1389509847],
['test_v091', 'tes_034', 3.965974, 8.838003, 1770342261],
['test_v091', 'tes_035', 1.895364, 13.862532, 767573198],
['test_v091', 'tes_036', 3.810319, 8.235668, 93662572],
['test_v091', 'tes_037', 2.499291, 12.622993, 402352184],
['test_v091', 'tes_038', 2.330371, 10.297273, 531180849],
['test_v091', 'tes_039', 2.176198, 13.301068, 1181135269],
['test_v091', 'tes_040', 3.03759, 10.487535, 2139256513],
['test_v091', 'tes_041', 1.85256, 11.332729, 896449641],
['test_v091', 'tes_042', 3.003271, 8.711204, 1953737667],
['test_v091', 'tes_043', 1.626733, 9.080571, 1147699748],
['test_v091', 'tes_044', 3.261719, 9.414759, 1463512287],
['test_v091', 'tes_045', 3.192057, 9.271862, 579545684],
['test_v091', 'tes_046', 4.220688, 8.547466, 1528125759],
['test_v091', 'tes_047', 4.434782, 13.242038, 769731987],
['test_v091', 'tes_048', 3.202422, 11.383961, 366952131],
['test_v091', 'tes_049', 4.084535, 13.588228, 1814820102],
['test_v091', 'tes_050', 3.821001, 8.340366, 31743050],
['test_v091', 'tes_051', 3.49198, 8.643124, 617328577],
['test_v091', 'tes_052', 4.212172, 8.176213, 2057618285],
['test_v091', 'tes_053', 3.959733, 11.608735, 10237173],
['test_v091', 'tes_054', 1.552316, 10.748524, 1475875932],
['test_v091', 'tes_055', 1.564018, 13.876694, 227984654],
['test_v091', 'tes_056', 1.702258, 10.60616, 620551715],
['test_v091', 'tes_057', 2.397292, 8.02433, 977583833],
['test_v091', 'tes_058', 3.043903, 12.976753, 231471737],
['test_v091', 'tes_059', 3.630171, 9.766927, 949998258],
['test_v091', 'tes_060', 3.165353, 8.182873, 1647438187],
['test_v091', 'tes_061', 4.100737, 9.583431, 1334337750],
['test_v091', 'tes_062', 2.835044, 9.511712, 2009555017],
['test_v091', 'tes_063', 3.898402, 13.154419, 1008295457],
['test_v091', 'tes_064', 3.687533, 12.549045, 492077388],
['test_v091', 'tes_065', 1.937781, 11.345543, 1490725694],
['test_v091', 'tes_066', 3.233588, 12.922226, 1445010447],
['test_v091', 'tes_067', 2.422296, 9.132274, 2016902070],
['test_v091', 'tes_068', 1.623398, 9.042493, 1821675768],
['test_v091', 'tes_069', 1.584363, 11.038949, 1714462802],
['test_v091', 'tes_070', 2.365867, 12.181538, 863618439],
['test_v091', 'tes_071', 2.866067, 12.821966, 447523896],
['test_v091', 'tes_072', 1.71463, 8.538502, 216962991],
['test_v091', 'tes_073', 4.09216, 11.358118, 1880677494],
['test_v091', 'tes_074', 3.169654, 11.39974, 403101764],
['test_v091', 'tes_075', 3.128706, 12.554222, 794075393],
['test_v091', 'tes_076', 2.415174, 11.762705, 1124357657],
['test_v091', 'tes_077', 1.745467, 9.502974, 592137757],
['test_v091', 'tes_078', 4.273326, 13.376222, 393992723],
['test_v091', 'tes_079', 3.314689, 9.177914, 1331140110],
['test_v091', 'tes_080', 4.406348, 12.567446, 1889822574],
['test_v091', 'tes_081', 2.914857, 9.176107, 381097534],
['test_v091', 'tes_082', 2.387657, 12.789134, 1145629917],
['test_v091', 'tes_083', 2.26418, 11.975824, 526160321],
['test_v091', 'tes_084', 3.919059, 9.515274, 1930407692],
['test_v091', 'tes_085', 3.008871, 10.034787, 1655523753],
['test_v091', 'tes_086', 3.795209, 8.011289, 2072236341],
['test_v091', 'tes_087', 1.710053, 10.501653, 294207622],
['test_v091', 'tes_088', 2.67209, 11.536013, 2088438069],
['test_v091', 'tes_089', 3.340493, 9.910423, 83985649],
['test_v091', 'tes_090', 2.013376, 13.982376, 1861284358],
['test_v091', 'tes_091', 2.736386, 13.233552, 533882430],
['test_v091', 'tes_092', 2.561572, 11.111092, 268216453],
['test_v091', 'tes_093', 2.802741, 12.408327, 1458800885],
['test_v091', 'tes_094', 1.993718, 11.974044, 1189993296],
['test_v091', 'tes_095', 2.46324, 10.394662, 1220812045],
['test_v091', 'tes_096', 3.587992, 10.174275, 923000794],
['test_v091', 'tes_097', 2.780594, 11.515258, 945900110],
['test_v091', 'tes_098', 4.150082, 11.624872, 482625629],
['test_v091', 'tes_099', 2.897177, 8.066446, 493853130],
['test_v091', 'tes_100', 1.832443, 13.893344, 1708334961],
['test_v091', 'tes_101', 4.124294, 12.779181, 750964033],
['test_v091', 'tes_102', 4.446175, 12.144751, 1665138160],
['test_v091', 'tes_103', 2.393101, 11.122964, 1943095022],
['test_v091', 'tes_104', 3.328517, 13.248316, 1729727062],
['test_v091', 'tes_105', 2.978642, 13.185379, 876723989],
['test_v091', 'tes_106', 2.732786, 11.976715, 102366617],
['test_v091', 'tes_107', 4.284952, 9.226554, 247631952],
['test_v091', 'tes_108', 2.899806, 13.372341, 1356502583],
['test_v091', 'tes_109', 4.331733, 11.825329, 450350936],
['test_v091', 'tes_110', 2.649449, 12.191701, 192737187],
['test_v091', 'tes_111', 4.374656, 8.506882, 1904180011],
['test_v091', 'tes_112', 2.137911, 9.206204, 1180337029],
['test_v091', 'tes_113', 2.227649, 11.331059, 1912792800],
['test_v091', 'tes_114', 4.470459, 11.361363, 1417461809],
['test_v091', 'tes_115', 2.595048, 10.561895, 1540352384],
['test_v091', 'tes_116', 4.057152, 8.314636, 1768269145],
['test_v091', 'tes_117', 3.987839, 9.566476, 1274403589],
['test_v091', 'tes_118', 1.848141, 8.994318, 2071996625],
['test_v091', 'tes_119', 3.407507, 10.978925, 583568070]
]
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()
def patch(files,hs,tp,seed):
    def edit(s,key,v):
        s,n=re.subn(r'^(\s*)\S+(\s+'+re.escape(key)+r'\s+.*)$',lambda m:m[1]+str(v)+m[2],s,flags=re.M)
        if n!=1: raise ValueError(key)
        return s
    fst=files[FST].decode()
    sea=files[SEA].decode()
    for k,v in [('ModCoupling',3),('NumCrctn',0),('TMax',300)]:fst=edit(fst,k,v)
    for k,v in [('WaveMod',2),('WaveHs',hs),('WaveTp',tp),('WaveSeed(1)',seed),('WaveDir',0.0)]:sea=edit(sea,k,v)
    md,n=re.subn(r'^(\s*[123]\s+main\s+\d+\s+\d+\s+835\.35\s+)20(\s+-\s*)$',lambda m:m[1]+'40'+m[2],files[MD].decode(),flags=re.M)
    if n!=3:raise ValueError("MD40")
    return {FST:fst.encode(),MD:md.encode(),SEA:sea.encode()}
def check(project,archive,exe,source,work):
    r=dict(status="INCOMPLETE",expected_cases=len(CASES),case_manifests_verified=0,patched_files_verified=0,
           work_decks_verified=0,legacy_deck_substitutions=0,missing_work_decks=[],issues=[],issue_count=0)
    def issue(tag):
        r["issue_count"]+=1
        if len(r["issues"])<25:r["issues"].append(tag)
    for name,p,h in [('executable',exe,EXE),('source_archive',archive,ARCH)]:
        try:found=digest(p) if p and p.is_file() else None
        except OSError:found=None
        r[name]={"expected_sha256":h,"actual_sha256":found,"status":("MATCH" if found==h else "MISSING" if not found else "MISMATCH")}
        if found!=h:issue(name+" "+r[name]["status"])
    if r["source_archive"]["status"]!="MATCH":return r
    with zipfile.ZipFile(archive) as z:
        m=json.loads(z.read(BASE+"input_hashes.json"))
        meta=json.loads(z.read(BASE+"report.json"))
        if meta["exe_sha256"]!=EXE or meta["status"]!="completed":raise ValueError("v0.3 report")
        files={n:z.read(BASE+n) for n in (FST,SEA,MD)}
    if not m or any(Path(n).is_absolute() or ".." in Path(n).parts or not re.fullmatch("[0-9a-f]{64}",v) for n,v in m.items()):raise ValueError("base manifest")
    for n,b in files.items():
        if hashlib.sha256(b).hexdigest()!=m[CASE+'/'+n]:raise ValueError("archive inputs")
    def matches(root,n,h):
        p=(root/n).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file():return False
        return digest(p)==h
    r["base_files_expected"]=len(m)
    r["base_files_verified"]=sum(matches(source,n,h) for n,h in m.items())
    if r["base_files_verified"]!=len(m):issue("base source incomplete or changed")
    for idx,(folder,case,hs,tp,seed) in enumerate(CASES,1):
        key=folder+'/'+case
        where=project/'results'/key
        expected=dict(m)
        changes=patch(files,hs,tp,seed)
        for n,b in changes.items():expected[CASE+'/'+n]=hashlib.sha256(b).hexdigest()
        try:
            actual=json.loads((where/'input_hashes.json').read_text())
            if actual==expected:r["case_manifests_verified"]+=1
            else:issue(key+" manifest differs")
        except (OSError,ValueError):issue(key+" manifest missing or invalid")
        for n in changes:
            if matches(where,n,expected[CASE+'/'+n]):r["patched_files_verified"]+=1
            else:issue(key+" missing or changed "+n)
        deck=work/key
        if case=="c00_s1" and folder=="surrogate_smoke_v081" and not deck.is_dir():
            old=work/'surrogate_smoke_01'/case
            if old.is_dir():deck=old;r['legacy_deck_substitutions']+=1
        if not deck.is_dir():r["missing_work_decks"].append(key)
        elif all(matches(deck,n,h) for n,h in expected.items()):r["work_decks_verified"]+=1
        else:issue(key+" work files missing or changed")
        if idx%20==0:print(f"{idx}/{len(CASES)}",flush=True)
    if r["issue_count"]==0:r["status"]="PASS" if not r["missing_work_decks"] else "PARTIAL"
    else:r["status"]="CHECK_REQUIRED"
    return r
def main():
    home=Path.home()
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root",type=Path)
    p.add_argument("--archive",type=Path)
    p.add_argument("--exe",type=Path)
    p.add_argument("--source",type=Path)
    p.add_argument("--work",type=Path)
    p.add_argument("--output-dir",type=Path,default=home/'Downloads')
    a=p.parse_args()
    roots=[Path.cwd(),home/'Downloads'/'MOOR-SAFE_v0.1.1',home/'Downloads'/'MOOR-SAFE']
    root=(a.project_root or next((p for p in roots if (p/'results/test_v091/tes_000/input_hashes.json').is_file()),roots[1])).expanduser().resolve()
    exe=a.exe or shutil.which("openfast") or next((f for f in [Path("/opt/homebrew/bin/openfast"),Path("/usr/local/bin/openfast")] if f.is_file()),None)
    archive=a.archive or root/"MOOR-SAFE_results_v03.zip"
    if not a.archive and not archive.is_file():archive=home/'Downloads'/archive.name
    try:
        report=check(root,archive,Path(exe).expanduser() if exe else None,a.source or root/'work/openfast_01',a.work or root/'work')
    except Exception as e:
        report={"status":"INCOMPLETE","error_type":type(e).__name__}
    report["scope"]="Bytes of identified files at verification, not historical timing, physical validity or solver rerun. Work folders checked against listed input files only."
    out=a.output_dir/("MOOR_SAFE_verification_"+datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")+".json")
    with out.open("x",encoding="utf-8") as f:json.dump(report,f,indent=2)
    print("Status:",report["status"]," Manifesty:",report.get("case_manifests_verified",0)," Katalogi work:",report.get("work_decks_verified",0))
    print("Raport:",out)
    return 0 if report["status"]=="PASS" else 2
if __name__=="__main__":sys.exit(main())
