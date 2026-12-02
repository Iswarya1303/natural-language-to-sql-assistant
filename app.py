import pandas as pd
import streamlit as st
from database import Database, ensure_database
from llm import Ollama, config
from assistant import Assistant

st.set_page_config(page_title='Northwind | NL2SQL Assistant', page_icon='📊', layout='wide')
st.title('Natural Language to SQL Assistant')
st.caption('Northwind • SQLite • local Qwen model • read-only analytics')
settings = config()

@st.cache_resource
def load_db():
    return Database(ensure_database(), max_rows=settings['max_rows'], timeout=settings['query_timeout_seconds'])

try:
    db = load_db()
except Exception as exc:
    st.error(f'Database setup failed: {exc}')
    st.stop()

with st.sidebar:
    st.header('System configuration')
    st.write('Model: ' + settings['model'])
    st.write('Read-only SQLite; one correction attempt.')
    st.dataframe(pd.DataFrame(list(db.counts.items()), columns=['Table','Rows']), hide_index=True)
    with st.expander('Database schema'):
        st.code(db.schema, language='sql')
    st.caption('Use the sample database only. No confidential data or credentials.')

examples = ['','List the names of all products.','Which five customers placed the most orders?','What are the monthly sales trends?','Which product is the best?','Delete all customer records.']
example = st.selectbox('Example question (optional)', examples)
question = st.text_area('Enter your business question', value=example, max_chars=1500, height=95, key='question_'+str(examples.index(example)))
if st.button('Run analysis', type='primary'):
    with st.spinner('Generating SQL, validating and retrieving results...'):
        st.session_state['last'] = Assistant(db, Ollama()).ask(question)
if 'last' in st.session_state:
    r = st.session_state['last']
    st.subheader('Question')
    st.write(r['question'])
    a,b,c = st.columns(3)
    a.metric('Status',r['status'])
    b.metric('Response time',f"{r['latency_seconds']:.2f} s")
    c.metric('Correction attempts',r['retry_count'])
    if r['status']=='SUCCESS': st.success(r['message'])
    else: st.warning(r['message'])
    st.subheader('Natural-language answer')
    st.text(r['answer'])
    if r['sql']:
        st.subheader('Generated SQL / status')
        st.code(r['sql'],language='sql')
    if r['retry_count']:
        with st.expander('Error recovery details'):
            st.code(r['initial_sql'],language='sql')
            st.write(r['initial_status'] + ': ' + r['initial_message'])
    if r['status']=='SUCCESS':
        st.subheader('Database results')
        df = pd.DataFrame(r['rows'],columns=r['columns'])
        # Streamlit requires unique display names; keep original SQL visible above.
        df.columns = [f'{name} [{i+1}]' if list(df.columns).count(name)>1 else name for i,name in enumerate(df.columns)]
        st.dataframe(df, hide_index=True, use_container_width=True)
        if r['truncated']: st.info('Results capped at the configured row limit.')
        st.download_button('Download results CSV',df.to_csv(index=False).encode('utf-8-sig'),'query_results.csv','text/csv')
        if r['explanation_status']=='ERROR': st.info('Explanation failed; the SQL result is available.')
