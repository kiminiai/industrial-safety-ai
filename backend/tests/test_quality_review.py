import csv
import pytest
from scripts.quality_review import review_rows,write_review,safe_cell

def sample():
    doc={'document_id':'doc1','metadata':{'work_step':'synthetic','current_measure':None,'additional_measure':'check'},'source_records':[{}]}
    return [{'contract_version':'risk-candidates-v1','quality_validated':False,'query':'synthetic','snapshot_id':'snapshot',
      'items':[{'candidate_id':'candidate','rank':1,'risk_factor':'risk','representative_document_id':'doc1','supporting_documents':[doc]}]}]

def test_review_preserves_provenance_without_automatic_judgement():
    rows=review_rows(sample());assert len(rows)==1
    assert rows[0]['source_role']=='representative'
    assert 'CURRENT_MEASURE_MISSING' in rows[0]['review_flags']
    for key in ('relevance_0_1_2','condition_alignment','measure_appropriateness','reviewer'):assert rows[0][key]==''

def test_supporting_measure_is_not_merged_into_representative():
    data=sample();data[0]['items'][0]['supporting_documents'].append({'document_id':'doc2','metadata':{'current_measure':'separate'},'source_records':[{},{}]})
    rows=review_rows(data)
    assert rows[0]['current_measure']=='' and rows[1]['current_measure']=='separate'
    assert rows[1]['source_role']=='supporting' and rows[1]['source_count']==2

@pytest.mark.parametrize('cell',['=1+1',' +cmd','-1','@SUM(A1)'])
def test_formula_like_cells_are_escaped(cell):assert safe_cell(cell).startswith("'")

def test_git_output_rejected(tmp_path):
    (tmp_path/'.git').mkdir()
    with pytest.raises(ValueError):write_review(sample(),tmp_path/'private.csv')

def test_does_not_overwrite_existing_review(tmp_path):
    path=tmp_path/'review.csv';write_review(sample(),path)
    with pytest.raises(FileExistsError):write_review(sample(),path)
    rows=list(csv.DictReader(path.open(encoding='utf-8-sig')));assert len(rows)==1

def test_missing_representative_rejected():
    data=sample();data[0]['items'][0]['representative_document_id']='missing'
    with pytest.raises(ValueError):review_rows(data)
