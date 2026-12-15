import { useEffect, useState } from 'react';
import {
  Activity, ArrowDownToLine, ArrowRight, Bell, Boxes, Check, ChevronDown,
  CircleHelp, Clock3, Database, FileCheck2, FileInput, FileOutput, Gauge,
  Layers3, Menu, MoreHorizontal, Play, Plus, Radio, Settings2,
  ShieldCheck, Sparkles, Workflow, X
} from 'lucide-react';

const services = [
  { id: 'definitions', name: 'Data Definitions', icon: Layers3, description: 'Define and manage payload schemas' },
  { id: 'extraction', name: 'Extraction Service', icon: FileInput, description: 'Connect sources and ingest data' },
  { id: 'transformation', name: 'Transformation Service', icon: Workflow, description: 'Shape payloads for downstream systems' },
  { id: 'loading', name: 'Loading Service', icon: ArrowDownToLine, description: 'Deliver processed data to targets' },
  { id: 'streaming', name: 'Streaming Service', icon: Radio, description: 'Manage real-time data streams' },
  { id: 'validation', name: 'Validation Service', icon: ShieldCheck, description: 'Check quality and enforce rules' },
  { id: 'reporting', name: 'Reporting Service', icon: FileCheck2, description: 'Monitor runs and operational health' },
];

const pageCopy = {
  definitions: { title: 'Data Definitions', kicker: 'SCHEMA MANAGEMENT', lead: 'Create and manage the contracts that power your data pipelines.', action: 'New definition', stats: [['12', 'Total definitions', '+2 this month'], ['08', 'Active schemas', 'Across 4 formats'], ['03', 'Pending review', 'Needs your attention'], ['99.8%', 'Schema coverage', 'Across active pipelines']] },
  extraction: { title: 'Extraction Service', kicker: 'DATA INGESTION', lead: 'Connect your sources and bring data into the processing platform.', action: 'Add source', stats: [['08', 'Connected sources', 'All systems operational'], ['1.2M', 'Records today', '+18.4% vs yesterday'], ['06', 'Active pipelines', 'Across 5 source types'], ['99.9%', 'Uptime', 'Last 30 days']] },
  transformation: { title: 'Transformation Service', kicker: 'DATA PROCESSING', lead: 'Build reusable transformations to prepare payloads for every destination.', action: 'New transformation', stats: [['14', 'Transformations', '4 reusable templates'], ['06', 'Active jobs', '2 running now'], ['98.6%', 'Success rate', '+1.2% this week'], ['2.4s', 'Avg. processing', '-0.3s this week']] },
  loading: { title: 'Loading Service', kicker: 'DATA DELIVERY', lead: 'Configure destinations and track payload delivery across your stack.', action: 'Add destination', stats: [['07', 'Destinations', 'Across 3 environments'], ['842K', 'Records delivered', 'Today'], ['04', 'Active load jobs', 'All on schedule'], ['99.7%', 'Delivery success', 'Last 7 days']] },
  streaming: { title: 'Streaming Service', kicker: 'REAL-TIME DATA', lead: 'Orchestrate event streams with the visibility to keep data flowing.', action: 'Create stream', stats: [['05', 'Active streams', 'No interruptions'], ['24.8K', 'Events / min', '+8.2% this hour'], ['18ms', 'Avg. latency', 'Within target'], ['3', 'Consumer groups', 'All caught up']] },
  validation: { title: 'Validation Service', kicker: 'DATA QUALITY', lead: 'Catch issues early with rules that keep every payload trustworthy.', action: 'Create rule', stats: [['26', 'Validation rules', 'Across 8 schemas'], ['99.2%', 'Pass rate', '+0.6% this week'], ['17', 'Issues flagged', '4 need attention'], ['06', 'Rule sets', '3 environments']] },
  reporting: { title: 'Reporting Service', kicker: 'INSIGHTS & MONITORING', lead: 'Get a clear view of pipeline performance and payload health.', action: 'Create report', stats: [['98.4%', 'Pipeline health', 'All systems normal'], ['2.8M', 'Records processed', 'Last 24 hours'], ['142', 'Pipeline runs', 'Last 24 hours'], ['04', 'Reports', '2 scheduled']] },
};

const activity = [
  { icon: Check, tone: 'green', title: 'Customer 360 schema published', detail: 'Data Definitions · v2.4', time: '12 min ago' },
  { icon: Workflow, tone: 'blue', title: 'Customer enrichment completed', detail: 'Transformation · 18,420 records', time: '38 min ago' },
  { icon: ShieldCheck, tone: 'violet', title: 'Validation passed', detail: 'Transaction Event · 99.8% pass rate', time: '1 hr ago' },
  { icon: Radio, tone: 'orange', title: 'Event stream is healthy', detail: 'Orders topic · 18ms latency', time: '2 hrs ago' },
];

function App() {
  const [active, setActive] = useState('definitions');
  const [toast, setToast] = useState('');
  const [mobileOpen, setMobileOpen] = useState(false);
  const [rows, setRows] = useState([]);
  const [range, setRange] = useState('Last 7 days');
  const [definitionName, setDefinitionName] = useState('');
  const [definitionMode, setDefinitionMode] = useState('existing');
  const [definitionDropdownOpen, setDefinitionDropdownOpen] = useState(false);
  const [editingExisting, setEditingExisting] = useState(false);
  const [newDefinitionName, setNewDefinitionName] = useState('');
  const [sourceType, setSourceType] = useState('');
  const [fileFormat, setFileFormat] = useState('');
  const [selectedDefinitionId, setSelectedDefinitionId] = useState('');
  const [selectedFile, setSelectedFile] = useState(null);
  const [savingDefinition, setSavingDefinition] = useState(false);
  const [definitionError, setDefinitionError] = useState('');
  const page = pageCopy[active];
  const selectedDefinition = rows.find(row => String(row.id) === selectedDefinitionId);
  const displayedDefinitions = selectedDefinition ? [selectedDefinition] : rows;
  const definitionOptions = rows.filter(row => row.definition_name.toLowerCase().includes(definitionName.trim().toLowerCase())).slice(0, 10);
  const pageStats = active === 'definitions'
    ? [[String(rows.length).padStart(2, '0'), 'Saved definitions', 'Stored in AWS RDS'], ['05', 'Source types', 'Available to define'], ['06', 'Flat file formats', 'Available to select'], ['100%', 'Persistence', 'PostgreSQL via API']]
    : page.stats;
  const notify = message => { setToast(message); window.setTimeout(() => setToast(''), 2600); };

  useEffect(() => {
    fetch('/api/data-definitions')
      .then(async response => {
        if (!response.ok) throw new Error('Could not load data definitions from the backend.');
        setRows(await response.json());
      })
      .catch(() => setDefinitionError('Could not connect to the API. Start the backend and check its AWS RDS connection.'));
  }, []);

  function createItem() {
    if (active === 'definitions') {
      setDefinitionMode('new');
      setDefinitionError('');
      return;
    }
    notify(`${page.action} flow is ready to connect to the backend`);
  }

  async function saveDefinition(event) {
    event.preventDefault();
    setSavingDefinition(true);
    setDefinitionError('');
    try {
      const response = await fetch(`/api/data-definitions/${selectedDefinitionId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          definition_name: newDefinitionName.trim(),
          data_source_type: sourceType,
          data_format: sourceType === 'flat_files' ? fileFormat : null,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'Could not update the data definition.');
      setRows(current => current.map(row => row.id === result.id ? result : row));
      if (sourceType === 'flat_files' && selectedFile) {
        const fileForm = new FormData();
        fileForm.append('file', selectedFile);
        const uploadResponse = await fetch(`/api/data-definitions/${selectedDefinitionId}/files`, { method: 'POST', body: fileForm });
        const uploadResult = await uploadResponse.json();
        if (!uploadResponse.ok) throw new Error(uploadResult.detail || 'Definition updated, but the replacement file could not be saved.');
      }
      setDefinitionName(result.definition_name);
      setSelectedFile(null);
      setEditingExisting(false);
      const fileInput = document.getElementById('definition-file');
      if (fileInput) fileInput.value = '';
      notify('Data definition updated');
    } catch (error) {
      setDefinitionError(error.message || 'Could not save the data definition. Check the backend and AWS RDS connection.');
    } finally {
      setSavingDefinition(false);
    }
  }

  async function createDefinition(event) {
    event.preventDefault();
    setSavingDefinition(true);
    setDefinitionError('');
    try {
      let response;
      if (sourceType === 'flat_files') {
        const formData = new FormData();
        formData.append('definition_name', newDefinitionName.trim());
        formData.append('data_source_type', sourceType);
        formData.append('data_format', fileFormat);
        formData.append('file', selectedFile);
        response = await fetch('/api/data-definitions/with-file', { method: 'POST', body: formData });
      } else {
        response = await fetch('/api/data-definitions', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ definition_name: newDefinitionName.trim(), data_source_type: sourceType }),
        });
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'Could not save the data definition.');
      setRows(current => [result, ...current]);
      setSelectedDefinitionId(String(result.id));
      setDefinitionName(result.definition_name);
      setNewDefinitionName('');
      setSourceType('');
      setFileFormat('');
      setSelectedFile(null);
      const fileInput = document.getElementById('new-definition-file');
      if (fileInput) fileInput.value = '';
      setDefinitionMode('existing');
      notify('Data definition saved');
    } catch (error) {
      setDefinitionError(error.message || 'Could not save the data definition.');
    } finally {
      setSavingDefinition(false);
    }
  }

  return <div className="app-shell">
    <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`}>
      <div className="brand"><div className="brand-mark"><Boxes size={20} strokeWidth={2.4}/></div><div className="brand-lockup"><div className="brand-word">DPP</div><div className="brand-tagline">Data Payload Processing Platform<br/>for various data payloads.</div></div><button className="mobile-close icon-button" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={18}/></button></div>
      <button className="workspace-switch"><div className="workspace-avatar">A</div><div className="workspace-copy"><strong>Acme Analytics</strong><span>Enterprise workspace</span></div><ChevronDown size={15}/></button>
      <div className="nav-label">WORKSPACE</div>
      <nav className="nav-list" aria-label="DPP services">{services.map(item => { const Icon = item.icon; return <button key={item.id} className={`nav-item ${active === item.id ? 'active' : ''}`} onClick={() => { setActive(item.id); setMobileOpen(false); }}><Icon size={18}/><span>{item.name}</span>{item.id === 'validation' && <i className="nav-dot"/>}</button>; })}</nav>
      <div className="sidebar-bottom"><div className="usage-card"><div className="usage-top"><span>Monthly usage</span><span>68%</span></div><div className="usage-track"><div/></div><p>6.8M of 10M records</p><button onClick={() => notify('Usage plan details opened')}>View usage <ArrowRight size={13}/></button></div><button className="nav-item bottom-link" onClick={() => notify('Settings are coming soon')}><Settings2 size={18}/><span>Settings</span></button><div className="profile"><div className="profile-avatar">JD</div><div className="profile-copy"><strong>Jordan Davis</strong><span>Platform admin</span></div><MoreHorizontal size={19}/></div></div>
    </aside>
    {mobileOpen && <button aria-label="Close navigation" className="scrim" onClick={() => setMobileOpen(false)}/>}
    <main className="main-area">
      <header className="topbar"><button className="mobile-menu icon-button" aria-label="Open menu" onClick={() => setMobileOpen(true)}><Menu size={20}/></button><div className="breadcrumbs"><span>Workspace</span><span className="crumb-sep">/</span><strong>{page.title}</strong></div><div className="topbar-actions"><div className="system-status"><span className="status-pulse"/>All systems operational</div><button className="icon-button help-button" aria-label="Help" onClick={() => notify('Help center opened')}><CircleHelp size={19}/></button><button className="icon-button notification-button" aria-label="Notifications" onClick={() => notify('You are all caught up')}><Bell size={19}/><i/></button><div className="top-avatar">JD</div></div></header>
      <div className="content"><div className="page-heading"><div><div className="eyebrow"><Sparkles size={13}/>{page.kicker}</div><h1>{page.title}</h1><p>{page.lead}</p></div><button className="primary-button" onClick={createItem}><Plus size={17}/>{page.action}</button></div>
      <section className="stats-grid" aria-label="Service overview">{pageStats.map((stat, i) => <article className="stat-card" key={stat[1]}><div className="stat-head"><span>{stat[1]}</span><span className={`stat-icon stat-icon-${i}`}><Gauge size={16}/></span></div><div className="stat-value">{stat[0]}</div><div className="stat-note"><span className="note-good"><Activity size={13}/></span>{stat[2]}</div></article>)}</section>
      {active === 'definitions' ? <>
        <section className="panel definition-form-panel">
          {definitionMode === 'new' ? <>
              <div className="panel-heading"><div><h2>Create data definition</h2><p>Enter the definition name and type. Flat file definitions can include an initial file.</p></div></div>
            <form className="definition-form vertical-definition-form new-definition-form" onSubmit={createDefinition}>
              <label className="form-field"><span>Data Definition Name <b>*</b></span><input value={newDefinitionName} onChange={event => setNewDefinitionName(event.target.value)} placeholder="Enter data definition name" maxLength={200} required /></label>
              <label className="form-field"><span>Data Definition Type <b>*</b></span><select value={sourceType} onChange={event => { setSourceType(event.target.value); setFileFormat(''); setSelectedFile(null); }} required><option value="" disabled>Select a data definition type</option><option value="flat_files">flat_files</option><option value="rdbms">rdbms</option><option value="no_sql_db">no_sql_db</option><option value="graph_db">graph_db</option><option value="datalake">datalake</option></select></label>
              {sourceType === 'flat_files' && <label className="form-field"><span>File Type <b>*</b></span><select value={fileFormat} onChange={event => setFileFormat(event.target.value)} required><option value="" disabled>Select a file type</option><option value="csv">csv</option><option value="json">json</option><option value="xml">xml</option><option value="parquet">parquet</option></select></label>}
              {sourceType === 'flat_files' && <label className="form-field upload-field"><span>Choose file <b>*</b></span><input id="new-definition-file" type="file" onChange={event => setSelectedFile(event.target.files?.[0] || null)} required /></label>}
              <div className="definition-actions"><button className="secondary-button" type="button" onClick={() => { setDefinitionMode('existing'); setDefinitionError(''); }}>Cancel</button><button className="primary-button save-definition-button" type="submit" disabled={savingDefinition}><Check size={16}/>{savingDefinition ? 'Saving…' : 'Save definition'}</button></div>
            </form>
          </> : <>
            <div className="panel-heading"><div><h2>Edit Data Definitions</h2><p>Select a definition to view available actions.</p></div></div>
            <form className={`definition-form vertical-definition-form ${editingExisting ? 'new-definition-form' : ''}`} onSubmit={saveDefinition}>
              {editingExisting ? <>
                <label className="form-field"><span>Data Definition Name <b>*</b></span><input value={newDefinitionName} onChange={event => setNewDefinitionName(event.target.value)} maxLength={200} required /></label>
                <label className="form-field"><span>Data Definition Type <b>*</b></span><select value={sourceType} onChange={event => { setSourceType(event.target.value); setFileFormat(''); setSelectedFile(null); }} required><option value="flat_files">flat_files</option><option value="rdbms">rdbms</option><option value="no_sql_db">no_sql_db</option><option value="graph_db">graph_db</option><option value="datalake">datalake</option></select></label>
                {sourceType === 'flat_files' && <label className="form-field"><span>File Type <b>*</b></span><select value={fileFormat} onChange={event => setFileFormat(event.target.value)} required><option value="" disabled>Select a file type</option><option value="csv">csv</option><option value="json">json</option><option value="xml">xml</option><option value="parquet">parquet</option></select></label>}
                {sourceType === 'flat_files' && <label className="form-field upload-field"><span>Replacement file</span><input id="definition-file" type="file" onChange={event => setSelectedFile(event.target.files?.[0] || null)} /></label>}
                <div className="definition-actions"><button className="secondary-button" type="button" onClick={() => { setNewDefinitionName(selectedDefinition.definition_name); setSourceType(selectedDefinition.data_source_type === 'nosql db' ? 'no_sql_db' : selectedDefinition.data_source_type); setFileFormat(selectedDefinition.data_format || ''); setSelectedFile(null); setEditingExisting(false); setDefinitionError(''); }}>Cancel</button><button className="primary-button save-definition-button" type="submit" disabled={savingDefinition}><Check size={16}/>{savingDefinition ? 'Saving…' : 'Save changes'}</button></div>
              </> : <>
                <div className="form-field definition-picker-field"><span>Data Definition Name <b>*</b></span><div className="definition-picker"><input id="definition-name" role="combobox" aria-autocomplete="list" aria-expanded={definitionDropdownOpen} aria-controls="definition-options" value={definitionName} onFocus={() => setDefinitionDropdownOpen(true)} onBlur={() => setDefinitionDropdownOpen(false)} onChange={event => { setDefinitionName(event.target.value); setSelectedDefinitionId(''); setEditingExisting(false); setSelectedFile(null); setDefinitionError(''); setDefinitionDropdownOpen(true); }} onKeyDown={event => { if (event.key === 'Escape') setDefinitionDropdownOpen(false); if (event.key === 'ArrowDown') setDefinitionDropdownOpen(true); }} placeholder="Type to search definitions" autoComplete="off" required /><button className="definition-picker-toggle" type="button" aria-label="Show data definitions" onMouseDown={event => event.preventDefault()} onClick={() => setDefinitionDropdownOpen(open => !open)}><ChevronDown size={16}/></button>{definitionDropdownOpen && <div className="definition-options" id="definition-options" role="listbox">{definitionOptions.length ? definitionOptions.map(row => <button type="button" role="option" aria-selected={String(row.id) === selectedDefinitionId} key={row.id} onMouseDown={event => event.preventDefault()} onClick={() => { setDefinitionName(row.definition_name); setSelectedDefinitionId(String(row.id)); setDefinitionDropdownOpen(false); setEditingExisting(false); setSelectedFile(null); setDefinitionError(''); }}>{row.definition_name}</button>) : <div className="definition-options-empty">{rows.length ? 'No matching definitions' : 'No saved definitions'}</div>}</div>}</div></div>
              </>}
            </form>
          </>}
          {definitionError && <div className="form-error" role="alert">{definitionError}</div>}
          {definitionMode === 'existing' && <div className="definitions-list">
            <div className="table-wrap"><table><thead><tr><th>DEFINITION NAME</th><th>DATA SOURCE TYPE</th><th>FILE FORMAT</th><th>CREATED</th></tr></thead><tbody>{displayedDefinitions.map(row => <tr key={row.id}><td><div className="definition-name"><span className="file-avatar violet"><Database size={16}/></span><strong>{row.definition_name}</strong></div></td><td><span className="format-pill">{row.data_source_type}</span></td><td><span className="version">{row.data_format || '—'}</span></td><td className="muted-cell">{new Date(row.created_at).toLocaleString()}</td></tr>)}</tbody></table>{displayedDefinitions.length === 0 && <div className="empty-state">No definitions saved yet.</div>}</div>
            <div className="table-footer"><span>Showing <strong>{displayedDefinitions.length ? 1 : 0}–{displayedDefinitions.length}</strong> of <strong>{selectedDefinition ? 1 : rows.length}</strong> definitions</span></div>
            {!editingExisting && <div className="definition-actions existing-definition-actions"><button className="secondary-button" type="button" onClick={() => { setSelectedDefinitionId(''); setDefinitionName(''); setSelectedFile(null); setDefinitionError(''); }}>Cancel</button><button className="secondary-button" type="button" disabled={!selectedDefinition} onClick={() => { if (!selectedDefinition) return; setNewDefinitionName(selectedDefinition.definition_name); setSourceType(selectedDefinition.data_source_type === 'nosql db' ? 'no_sql_db' : selectedDefinition.data_source_type); setFileFormat(selectedDefinition.data_format || ''); setSelectedFile(null); setEditingExisting(true); setDefinitionError(''); }}>Edit</button></div>}
          </div>}
        </section>
      </> : <section className="panel service-panel"><div className="panel-heading"><div><h2>{page.title} overview</h2><p>{page.description}</p></div><button className="filter-button" onClick={() => setRange(range === 'Last 7 days' ? 'Last 30 days' : 'Last 7 days')}><Clock3 size={15}/>{range}<ChevronDown size={15}/></button></div><div className="service-hero"><div className="hero-copy"><span className="hero-kicker"><span className="status-pulse"/>SERVICE HEALTHY</span><h3>Your {page.title.toLowerCase()} is running smoothly</h3><p>Activity and performance metrics are updated in real time across your workspace.</p><button className="secondary-button" onClick={() => notify('Service configuration opened')}>Configure service <ArrowRight size={15}/></button></div><div className="hero-visual"><div className="visual-orbit orbit-one"/><div className="visual-orbit orbit-two"/><div className="visual-core"><Boxes size={31}/></div><span className="visual-node node-one"><Check size={13}/></span><span className="visual-node node-two"><Activity size={13}/></span><span className="visual-node node-three"><Database size={13}/></span></div></div><div className="panel-heading activity-heading"><div><h2>Recent activity</h2><p>Latest events across this service</p></div><button className="text-button" onClick={() => notify('Showing full activity log')}>Activity log <ArrowRight size={14}/></button></div><div className="activity-list">{activity.map((item, i) => { const Icon = item.icon; return <div className="activity-row" key={item.title}><span className={`activity-icon ${item.tone}`}><Icon size={16}/></span><div className="activity-copy"><strong>{item.title}</strong><span>{item.detail}</span></div><time>{item.time}</time>{i === 0 && <span className="new-tag">NEW</span>}</div>; })}</div></section>}
      <section className="bottom-grid"><div className="panel pipeline-card"><div className="panel-heading"><div><h2>Pipeline activity</h2><p>Payloads processed over time</p></div><button className="filter-button compact-filter" onClick={() => setRange(range === 'Last 7 days' ? 'Last 30 days' : 'Last 7 days')}>{range}<ChevronDown size={14}/></button></div><div className="chart-summary"><strong>284,392</strong><span className="chart-growth"><Activity size={13}/>12.8%</span><span className="chart-period">vs previous 7 days</span></div><div className="chart-area"><div className="chart-y"><span>60k</span><span>40k</span><span>20k</span><span>0</span></div><div className="chart-graph"><div className="grid-line line-1"/><div className="grid-line line-2"/><div className="grid-line line-3"/><svg viewBox="0 0 640 130" preserveAspectRatio="none" role="img" aria-label="Payload processing trend"><defs><linearGradient id="fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#7067e8" stopOpacity=".2"/><stop offset="1" stopColor="#7067e8" stopOpacity="0"/></linearGradient></defs><path className="chart-fill" d="M0 100 C30 94 37 78 72 83 S112 96 143 74 S180 64 215 71 S252 87 286 58 S326 66 357 46 S396 57 428 35 S465 53 500 38 S537 49 570 23 S608 36 640 13 L640 130 L0 130Z"/><path className="chart-line" d="M0 100 C30 94 37 78 72 83 S112 96 143 74 S180 64 215 71 S252 87 286 58 S326 66 357 46 S396 57 428 35 S465 53 500 38 S537 49 570 23 S608 36 640 13"/></svg><div className="chart-x"><span>Mon</span><span>Tue</span><span>Wed</span><span>Thu</span><span>Fri</span><span>Sat</span><span>Sun</span></div></div></div></div><div className="panel quick-card"><div className="panel-heading"><div><h2>Quick actions</h2><p>Shortcuts to common tasks</p></div><MoreHorizontal size={19} className="subtle-icon"/></div><button className="quick-action" onClick={() => { setActive('definitions'); createItem(); }}><span className="quick-icon violet"><Layers3 size={17}/></span><span><strong>Create a data definition</strong><small>Define a new payload schema</small></span><ArrowRight size={16}/></button><button className="quick-action" onClick={() => { setActive('extraction'); notify('New pipeline setup started'); }}><span className="quick-icon blue"><Play size={16}/></span><span><strong>Set up a pipeline</strong><small>Connect a source and destination</small></span><ArrowRight size={16}/></button><button className="quick-action" onClick={() => { setActive('validation'); notify('Validation results opened'); }}><span className="quick-icon green"><ShieldCheck size={17}/></span><span><strong>Review validation results</strong><small>17 payloads need attention</small></span><ArrowRight size={16}/></button><button className="quick-action" onClick={() => { setActive('reporting'); notify('New report setup started'); }}><span className="quick-icon orange"><FileOutput size={17}/></span><span><strong>Generate a report</strong><small>Summarize recent pipeline runs</small></span><ArrowRight size={16}/></button></div></section>
      <footer className="footer"><span>© 2026 DPP Platform</span><span>Built for reliable data operations <span className="footer-heart">♥</span></span><button onClick={() => notify('Documentation opened')}>Documentation <ArrowRight size={12}/></button></footer>
      </div>
    </main>{toast && <div className="toast"><Check size={16}/>{toast}</div>}
  </div>;
}

export default App;
