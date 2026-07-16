import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../api/axios';

export default function Documents() {
  const navigate = useNavigate();
  const [documents, setDocuments] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState('');
  const tenantId = localStorage.getItem('tenantId');

  // useEffect with empty [] runs once on component mount — like componentDidMount
  useEffect(() => {
    fetchDocuments();
  }, []);

  const fetchDocuments = async () => {
    try {
      const res = await api.get(`/api/v1/documents?tenantId=${tenantId}`);
      setDocuments(res.data.data || []);
    } catch (err) {
      console.error('Failed to fetch documents', err);
    }
  };

  const handleUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    setUploading(true);
    setMessage('');
    try {
      // FormData is the browser's multipart/form-data builder
      const formData = new FormData();
      formData.append('file', file);
      const res = await api.post(`/api/v1/documents/upload?tenantId=${tenantId}`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setMessage(`Uploaded: ${res.data.data.fileName} — Status: ${res.data.data.status}`);
      setTimeout(fetchDocuments, 2000);
    } catch (err) {
      setMessage('Upload failed: ' + (err.response?.data?.error || err.message));
    } finally {
      setUploading(false);
    }
  };

  const handleLogout = () => {
    localStorage.clear();
    navigate('/login');
  };

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <h1 style={styles.title}>Documents</h1>
        <div style={styles.nav}>
          <button style={styles.navBtn} onClick={() => navigate('/chat')}>Chat</button>
          <button style={{ ...styles.navBtn, background: '#e53e3e' }} onClick={handleLogout}>Logout</button>
        </div>
      </div>

      <div style={styles.uploadBox}>
        <label style={styles.uploadLabel}>
          {uploading ? 'Uploading...' : 'Click to upload a PDF or Word document'}
          <input type="file" accept=".pdf,.doc,.docx" onChange={handleUpload} style={{ display: 'none' }} disabled={uploading} />
        </label>
        {message && <p style={styles.message}>{message}</p>}
      </div>

      <div style={styles.list}>
        {documents.length === 0 ? (
          <p style={styles.empty}>No documents uploaded yet.</p>
        ) : (
          documents.map((doc) => (
            <div key={doc.id} style={styles.docCard}>
              <span style={styles.docName}>{doc.originalFileName}</span>
              <span style={{ ...styles.badge, background: statusColor(doc.status) }}>{doc.status}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function statusColor(status) {
  switch (status) {
    case 'COMPLETED': return '#38a169';
    case 'PROCESSING': return '#d69e2e';
    case 'FAILED': return '#e53e3e';
    default: return '#718096';
  }
}

const styles = {
  container: { maxWidth: '800px', margin: '0 auto', padding: '32px 16px' },
  header: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' },
  title: { margin: 0, fontSize: '24px', fontWeight: '700' },
  nav: { display: 'flex', gap: '8px' },
  navBtn: { padding: '8px 16px', background: '#4f46e5', color: '#fff', border: 'none', borderRadius: '6px', cursor: 'pointer', fontWeight: '600' },
  uploadBox: { border: '2px dashed #cbd5e0', borderRadius: '8px', padding: '32px', textAlign: 'center', marginBottom: '24px', background: '#f7fafc' },
  uploadLabel: { cursor: 'pointer', color: '#4f46e5', fontWeight: '600', fontSize: '15px' },
  message: { marginTop: '12px', color: '#4a5568', fontSize: '13px' },
  list: { display: 'flex', flexDirection: 'column', gap: '10px' },
  docCard: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: '#fff', padding: '14px 18px', borderRadius: '8px', boxShadow: '0 1px 4px rgba(0,0,0,0.08)' },
  docName: { fontSize: '14px', color: '#2d3748' },
  badge: { padding: '4px 10px', borderRadius: '12px', color: '#fff', fontSize: '12px', fontWeight: '600' },
  empty: { color: '#a0aec0', textAlign: 'center', marginTop: '32px' },
};
