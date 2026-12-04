"""Rebuild README figures from saved aggregates only; never score or infer.

Optional dependency: ReportLab. PDF previews are opt-in and not submission files.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from reportlab.graphics.shapes import Drawing, Rect, String, Line
from reportlab.graphics import renderSVG, renderPDF
from reportlab.lib.colors import HexColor, Color

ROOT=Path(__file__).resolve().parents[1]
INK='#12263A'; MUTED='#536879'; TEAL='#007F7A'; BLUE='#366CBA'; AMBER='#B27610'; RED='#B5484D'; LIGHT='#EDF3F5'
sources=set()


def load(relative):
    p=ROOT/relative;sources.add(p)
    if p.suffix=='.csv':
        with p.open(newline='') as f:return list(csv.DictReader(f))
    return json.loads(p.read_text())


def text(d,x,y,s,size=14,color=INK,font='Helvetica',anchor='start'):
    d.add(String(x,y,str(s),fontName=font,fontSize=size,fillColor=HexColor(color),textAnchor=anchor))


def rect(d,x,y,w,h,color):d.add(Rect(x,y,w,h,fillColor=HexColor(color),strokeColor=None))


def frame(title,subtitle,height=580):
    d=Drawing(1120,height);rect(d,0,0,1120,height,'#FFFFFF');rect(d,36,height-55,5,28,TEAL)
    text(d,55,height-47,title,25,font='Helvetica-Bold');text(d,55,height-75,subtitle,13,MUTED)
    return d


def footer(d,line):
    d.add(Line(55,57,1065,57,strokeColor=HexColor('#DCE5E9')))
    text(d,55,33,line,11,MUTED)


def build(previews=None):
    figures={}
    m=load('results/final_experiment/metrics.json')
    d=frame('A useful answer is only one part of the outcome','Frozen final experiment | all scheduled cases retained | n = 150')
    counts=[m['correct'],sum(m['confusion'][a][b] for a in ('small','fit','large') for b in ('small','fit','large') if a!=b),sum(r['abstained'] for r in m['confusion'].values()),sum(r['error'] for r in m['confusion'].values())]
    names=['Correct prediction','Wrong class prediction','Abstention','Technical failure'];colors=[TEAL,RED,AMBER,MUTED]
    x=55
    for n,color in zip(counts,colors):
        w=1010*n/m['scheduled'];rect(d,x,350,w,75,color)
        if w>40:text(d,x+w/2,379,n,21,'#FFFFFF','Helvetica-Bold','middle')
        x+=w
    for i,(name,n,color) in enumerate(zip(names,counts,colors)):
        col=i%2;row=i//2;x=55+col*520;y=280-row*68
        rect(d,x,y-2,12,12,color);text(d,x+24,y,name,15);text(d,x+470,y,f'{n}/150',17,color,'Helvetica-Bold','end')
    text(d,55,112,'Accuracy among answers: 34/46 = 73.91%     |     Coverage: 46/150 = 30.67%',16,INK,'Helvetica-Bold')
    footer(d,'Source: results/final_experiment/metrics.json. Abstentions and errors are not wrong class predictions.')
    figures['final_outcomes']=d

    d=frame('Where the decisions went','Actual self-reported fit by saved A3 outcome | counts, not normalised percentages')
    cols=['small','fit','large','abstained','error'];rows=['small','fit','large']
    for j,c in enumerate(cols):text(d,285+j*156,432,c,15,INK,'Helvetica-Bold','middle')
    for i,a in enumerate(rows):
        y=330-i*90;text(d,170,y+28,a,16,INK,'Helvetica-Bold','end')
        for j,b in enumerate(cols):
            n=m['confusion'][a][b];base=HexColor(TEAL if j<3 else AMBER if j==3 else MUTED)
            strength=.07+.85*n/72
            fill=Color(1-(1-base.red)*strength,1-(1-base.green)*strength,1-(1-base.blue)*strength)
            d.add(Rect(210+j*156,y,147,78,fillColor=fill,strokeColor=None))
            text(d,283+j*156,y+29,n,23,'#FFFFFF' if strength>.6 else INK,'Helvetica-Bold','middle')
    text(d,55,101,'Read across each actual class. Abstention and error columns remain in the full denominator.',13,MUTED)
    footer(d,'Source: metrics.json. Macro F1 uses small/fit/large; abstentions/errors contribute missed true labels.')
    figures['confusion_matrix']=d

    methods=load('results/final_experiment/method_comparison.csv')
    d=frame('Compare methods on the same cases','Left: correct / all 150 cases. Right: correct / the same 46 cases answered by A3.',650)
    display=[('A3','Three-role workflow'),('training_majority','Training majority'),('eligible_item_size_majority','Item/size majority'),('similarity_only_weighted_vote','Similarity vote')]
    for panel,(scope,denom,left) in enumerate([('full_150',150,275),('answered_46',46,700)]):
        text(d,left,533,f'n = {denom}',15,INK,'Helvetica-Bold')
        for i,(method,name) in enumerate(display):
            row=next(r for r in methods if r['scope']==scope and r['method']==method)
            y=451-i*88;value=float(row['full_sample_accuracy']);color=TEAL if method=='A3' else BLUE
            if panel==0:text(d,55,y+13,name,14)
            rect(d,left,y,310,30,LIGHT);rect(d,left,y,310*value,30,color)
            text(d,left,y-20,f"{row['correct']}/{denom} = {100*value:.2f}%",13,color)
    text(d,55,117,'Item/size majority leads on both comparisons. This chart does not establish statistical significance.',14,INK,'Helvetica-Bold')
    footer(d,'Source: method_comparison.csv. Answered-subset results cannot be compared to another method\'s full-sample result.')
    figures['baseline_comparison']=d

    v=load('results/engineering_validation/v1_v2_summary.json')
    d=frame('A better interface did not produce better predictions','Same six validation cases | v1 preserved | engineering revision, not a population estimate')
    items=[('A2 outputs accepted',v['v1_A2_accepted'],v['v2_A2_accepted']),('A2 usable branches',0,v['v2_A2_usable']),('Correct A3 predictions',v['v1_A3_metrics']['correct'],v['v2_A3_metrics']['correct'])]
    for i,(label,v1,v2) in enumerate(items):
        y=370-i*95;text(d,55,y+17,label,16,INK,'Helvetica-Bold')
        for x,value,color,version in [(405,v1,BLUE,'v1'),(740,v2,TEAL,'v2')]:
            rect(d,x,y,230,30,LIGHT);rect(d,x,y,230*value/6,30,color)
            text(d,x,y+43,version,13,MUTED);text(d,x+245,y+8,f'{value}/6',16,color,'Helvetica-Bold')
    text(d,55,94,'A2 v2: unique quote offsets computed by code; observed output threshold 2,400, not a backend cap.',13,MUTED)
    footer(d,'Source: v1_v2_summary.json. v2 reused A1; new-token totals are not full-workflow cost comparisons.')
    figures['engineering_revision']=d

    notes=load('results/manual_review/student_reviews.csv');outcomes=load('results/manual_review/recorded_outcomes.json')
    d=frame('Evidence support and predictive agreement are different questions','Eight retrospective diagnostic cards | AI-assisted student review | no representative-sample claim',700)
    headers=[(55,'Card'),(215,'A3 decision'),(410,'Recorded outcome'),(655,'Machine result'),(900,'Student support')]
    for x,label in headers:text(d,x,582,label,14,INK,'Helvetica-Bold')
    for i,n in enumerate(notes):
        o=next(x for x in outcomes if x['card_id']==n['card_id']);y=533-i*48
        if i%2==0:rect(d,43,y-13,1034,42,LIGHT)
        machine=o['machine_scored_outcome'];label='Correct' if machine=='correct_class_prediction' else 'Wrong class' if machine=='wrong_class_prediction' else 'Abstention / miss'
        values=[n['card_id'],o['saved_A3_prediction'] or 'abstained',o['recorded_self_reported_fit'],label,n['student_support_label']]
        for (x,_),value in zip(headers,values):text(d,x,y,value,13)
    footer(d,'Sources: student_reviews.csv and recorded_outcomes.json. Saved wording retained; no semantic correctness inferred.')
    figures['manual_review_summary']=d

    (ROOT/'figures').mkdir(exist_ok=True)
    for name,drawing in figures.items():
        renderSVG.drawToFile(drawing,str(ROOT/'figures'/(name+'.svg')))
        if previews:
            previews.mkdir(parents=True,exist_ok=True)
            renderPDF.drawToFile(drawing,str(previews/(name+'.pdf')))
    write={'generator':'tools/make_figures.py','generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sources)},
           'figures':{name+'.svg':hashlib.sha256((ROOT/'figures'/(name+'.svg')).read_bytes()).hexdigest() for name in figures},
           'original_metrics_recomputed':False,'model_calls':0}
    (ROOT/'provenance/figure_sources.json').write_text(json.dumps(write,indent=2)+'\n')
    print('Generated five source-linked SVG figures; no original scoring changed.')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--previews',type=Path);a=p.parse_args();build(a.previews)
