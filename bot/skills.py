"""The skills an ad names, from a fixed list. docs/skills.js gets the same list to read a résumé in the browser."""

import re

from .classify import to_lines

# Name, then the pattern when the name alone would miss it or match something else. Case counts for the ones in capitals.
_LIST = [
    ("Python",), ("Java", r"Java(?! ?Script)"), ("JavaScript", r"JavaScript|\bJS\b|ES6"), ("TypeScript",), ("C++", r"C\+\+|C/C\+\+"), ("C", r"(?:\bC,|\bC/C\+\+|\bC (?:programming|language)|\bC and C\+\+|\bin C\b)(?!\w)"),
    ("C#", r"C#|\.NET"), ("Go", r"Golang|\bGo(?=,| programming|/)"), ("Rust", r"\bRust\b"), ("Swift", r"\bSwift(?:UI)?\b"), ("Kotlin",), ("Ruby", r"\bRuby\b"), ("PHP", r"\bPHP\b"), ("R", r"\bR(?=,| programming| or Python|/Python| and Python| studio|Studio)|(?:Python|SQL|SAS|MATLAB)(?:,| or| and|/) ?R\b"),
    ("MATLAB", r"(?i:matlab)"), ("SQL", r"SQL|Postgres|MySQL"), ("NoSQL", r"NoSQL|MongoDB|DynamoDB"), ("HTML/CSS", r"HTML5?|CSS3?"), ("React", r"React(?:\.?js| Native)?\b(?! to)"), ("Node.js", r"Node(?:\.?js|JS)"), ("Angular", r"\bAngular"), ("Vue", r"\bVue"),
    ("Django", r"Django|Flask|FastAPI"), ("Spring", r"Spring Boot"), ("REST APIs", r"REST(?:ful)?\b(?= ?(?:APIs?|services|,))|\bAPI (?:design|development|integration)"), ("GraphQL",), ("Git", r"\bGit(?:Hub|Lab)?\b"), ("Linux", r"Linux|Unix"), ("Bash", r"\bBash\b|(?i:shell scripting)"),
    ("Docker",), ("Kubernetes", r"Kubernetes|\bK8s\b"), ("AWS", r"\bAWS\b|Amazon Web Services"), ("Azure", r"\bAzure\b"), ("Google Cloud", r"\bGCP\b|Google Cloud"), ("Terraform",), ("CI/CD", r"CI/CD|Jenkins|GitHub Actions"),
    ("Machine learning", r"(?i:machine learning|deep learning)|\bML\b"), ("PyTorch",), ("TensorFlow", r"(?i:tensorflow)|Keras"), ("LLMs", r"\bLLMs?\b|(?i:large language model|generative ai)"), ("Computer vision", r"(?i:computer vision)|OpenCV"), ("NLP", r"\bNLP\b|(?i:natural language processing)"),
    ("Pandas", r"(?i:\bpandas\b|\bnumpy\b)"), ("Spark", r"\b(?:Py|Apache )?Spark\b"), ("Tableau",), ("Power BI", r"(?i:power ?bi)"), ("Excel", r"\bExcel\b(?! (?:in|at|as)\b)"), ("PowerPoint", r"(?i:powerpoint)"), ("Statistics", r"(?i:\bstatistic(?:s|al)\b)"), ("Data analysis", r"(?i:data analy(?:sis|tics)|analy[sz]e data|analy[sz]ing data)"), ("Data visualization", r"(?i:data visuali[sz]ation)"),
    ("SAS", r"\bSAS\b"), ("Snowflake", r"\bSnowflake\b"), ("SAP", r"\bSAP\b"), ("Salesforce", r"\bSalesforce\b"), ("HubSpot", r"(?i:hubspot)"), ("Jira", r"(?i:\bjira\b)"), ("Agile", r"\bAgile\b|(?i:scrum)"), ("Project management", r"(?i:project management)"), ("Product management", r"(?i:product management)"),
    ("Cybersecurity", r"(?i:cyber ?security|information security|network security)"), ("Networking", r"\bTCP/IP\b|\bCCNA\b|(?i:computer network)"), ("Embedded systems", r"(?i:embedded (?:systems?|software|c\b|programming))|\bRTOS\b|(?i:firmware)"), ("FPGA", r"\bFPGAs?\b"), ("Verilog", r"(?i:verilog|vhdl)"), ("PCB design", r"\bPCBA?\b|(?i:altium|kicad)"),
    ("Circuit design", r"(?i:circuit (?:design|analysis)|analog design)"), ("Oscilloscope", r"(?i:oscilloscope|multimeter)"), ("Soldering", r"(?i:solder)"), ("Arduino", r"(?i:arduino|raspberry pi)"), ("PLC", r"\bPLCs?\b|(?i:ladder logic)"), ("Robotics", r"(?i:robotics)|\bROS2?\b"), ("Controls", r"(?i:control (?:systems?|theory))|(?i:simulink)"),
    ("SolidWorks", r"(?i:solid ?works)"), ("AutoCAD", r"(?i:autocad)"), ("CATIA", r"\bCATIA\b"), ("Creo", r"\bCreo\b"), ("Siemens NX", r"\bSiemens NX\b|\bNX\b"), ("CAD", r"\bCAD\b|(?i:computer[- ]aided design)"), ("Revit", r"(?i:\brevit\b)"), ("Civil 3D", r"(?i:civil ?3d)"), ("GIS", r"\bGIS\b|ArcGIS"), ("FEA", r"\bFEA\b|(?i:finite element)|\bANSYS\b|\bAnsys\b"), ("CFD", r"\bCFD\b"),
    ("GD&T", r"GD&(?:amp;)?T"), ("Machining", r"\bCNC\b|(?i:machining|machine shop)"), ("3D printing", r"(?i:3[- ]?d print|additive manufacturing)"), ("Thermodynamics", r"(?i:thermodynamics|heat transfer)"), ("Lean/Six Sigma", r"(?i:six sigma|lean manufacturing)"), ("Supply chain", r"(?i:supply chain)"), ("Quality control", r"(?i:quality (?:control|assurance))"),
    ("Lab skills", r"(?i:laboratory (?:skills|techniques|experience)|wet lab|lab experience|pipett)"), ("PCR", r"\bq?PCR\b"), ("Cell culture", r"(?i:cell culture)"), ("HPLC", r"\bHPLC\b"), ("Chemistry", r"(?i:analytical chemistry|organic chemistry)"), ("Bioinformatics", r"(?i:bioinformatics|genomics)"), ("Clinical research", r"(?i:clinical (?:research|trial))"), ("CPR", r"\bCPR\b|\bBLS\b"),
    ("Accounting", r"(?i:\baccounting\b)|\bGAAP\b"), ("QuickBooks", r"(?i:quickbooks)"), ("Financial modeling", r"(?i:financial model|\bdcf\b|\bvaluation)"), ("Bloomberg", r"(?i:bloomberg terminal|capital ?iq|factset)"), ("Financial analysis", r"(?i:financial (?:analysis|statement))"), ("Tax", r"(?i:tax (?:preparation|return|research))"), ("Audit", r"(?i:\baudit(?:s|ing)?\b)"),
    ("Figma", r"(?i:figma)"), ("Photoshop", r"(?i:photoshop)"), ("Illustrator", r"\bIllustrator\b"), ("InDesign", r"(?i:indesign)"), ("Adobe Creative Suite", r"(?i:adobe (?:creative|suite))"), ("Premiere/After Effects", r"(?i:premiere pro|after effects|final cut)"), ("Canva", r"\bCanva\b"), ("Video editing", r"(?i:video (?:editing|production))"), ("Photography", r"(?i:photograph)"), ("UX research", r"(?i:user research|ux research|usability test)"), ("Graphic design", r"(?i:graphic design)"),
    ("Blender/Maya", r"\bBlender\b|\bMaya\b"), ("Unity", r"\bUnity(?: ?3D| engine)?\b(?=,|\.| or| and|/| engine)"), ("Unreal", r"\bUnreal\b"),
    ("Social media", r"(?i:social media)"), ("Content writing", r"(?i:copywriting|content (?:writing|creation)|blog post)"), ("SEO", r"\bSEO\b"), ("Google Analytics", r"(?i:google analytics)|\bGA4\b"), ("Email marketing", r"(?i:email marketing|mailchimp)"), ("Paid ads", r"(?i:google ads|paid (?:media|search|social)|meta ads)"), ("Market research", r"(?i:market research)"), ("CRM", r"\bCRM\b"), ("Event planning", r"(?i:event (?:planning|coordination))"), ("Public speaking", r"(?i:public speaking|presentation skills)"),
    ("Legal research", r"(?i:legal research|westlaw|lexis)"), ("Teaching", r"(?i:tutoring|teaching assistant|teaching experience)"), ("Customer service", r"(?i:customer service)"), ("Sales", r"(?i:cold call|sales experience|lead generation|prospecting)"), ("Spanish", r"\bSpanish\b"), ("French", r"\bFrench\b"), ("Mandarin", r"\bMandarin\b|\bChinese\b"), ("German", r"\bGerman\b"), ("Japanese", r"\bJapanese\b"),
]
NAMES = [row[0] for row in _LIST]
# "(?i:" marks the parts where capitals do not matter; JavaScript gets them spelled out as [aA].
_SPELLED = re.compile(r"\(\?i:")


def _spell(pattern: str) -> str:
    """Replace (?i:...) by [aA] pairs, so Python and JavaScript read the same pattern."""
    out, depth, i = [], [], 0
    while i < len(pattern):
        if pattern.startswith("(?i:", i):
            out.append("(?:")
            depth.append(True)
            i += 4
            continue
        char = pattern[i]
        if char == "\\":
            out.append(pattern[i : i + 2])
            i += 2
            continue
        if char == "(":
            depth.append(depth[-1] if depth else False)
        elif char == ")":
            depth.pop()
        in_class = char.isalpha() and pattern.rfind("[", 0, i) > pattern.rfind("]", 0, i)
        out.append(f"[{char.lower()}{char.upper()}]" if char.isalpha() and depth and depth[-1] and not in_class else char)
        i += 1
    return "".join(out)


SOURCES = [_spell(row[1] if len(row) > 1 else re.escape(row[0])) for row in _LIST]
_PATTERNS = [re.compile(source, re.A) for source in SOURCES]
# Lines about the company or the law name tools nobody asks the applicant for.
_ABOUT = re.compile(r"\b(?:equal opportunity|accommodation|our (?:customers|clients|platform|products?)|we are a|founded|headquartered|benefits|401)\b", re.I)
MOST = 14


def read(description: str) -> list[int]:
    """Positions in NAMES, in the order of the list."""
    text = "\n".join(line for line in to_lines(description) if not _ABOUT.search(line))
    return [i for i, pattern in enumerate(_PATTERNS) if pattern.search(text)][:MOST]
