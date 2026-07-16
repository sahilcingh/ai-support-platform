import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../api/axios';

export default function Login() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ slug: '', email: '', password: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      const res = await api.post('/api/v1/auth/login', form);
      const { accessToken, refreshToken } = res.data.data;

      // Store tokens in localStorage
      localStorage.setItem('accessToken', accessToken);
      localStorage.setItem('refreshToken', refreshToken);

      // Decode JWT payload (base64) to extract tenantId without any library
      // JWT format: header.payload.signature — payload is base64url encoded JSON
      const payload = JSON.parse(atob(accessToken.split('.')[1]));
      localStorage.setItem('tenantId', payload.tenantId);
      localStorage.setItem('role', payload.role);

      navigate('/documents');
    } catch (err) {
      setError(err.response?.data?.error || 'Login failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={styles.container}>
      <div style={styles.card}>
        <h1 style={styles.title}>AiShield</h1>
        <p style={styles.subtitle}>AI Support Platform</p>
        <form onSubmit={handleSubmit} style={styles.form}>
          <input
            style={styles.input}
            name="slug"
            placeholder="Company Slug (e.g. acme)"
            value={form.slug}
            onChange={handleChange}
            required
          />
          <input
            style={styles.input}
            name="email"
            type="email"
            placeholder="Email"
            value={form.email}
            onChange={handleChange}
            required
          />
          <input
            style={styles.input}
            name="password"
            type="password"
            placeholder="Password"
            value={form.password}
            onChange={handleChange}
            required
          />
          {error && <p style={styles.error}>{error}</p>}
          <button style={styles.button} type="submit" disabled={loading}>
            {loading ? 'Logging in...' : 'Login'}
          </button>
        </form>
      </div>
    </div>
  );
}

const styles = {
  container: { display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh', background: '#f0f2f5' },
  card: { background: '#fff', padding: '40px', borderRadius: '8px', boxShadow: '0 2px 16px rgba(0,0,0,0.1)', width: '360px' },
  title: { margin: 0, fontSize: '28px', fontWeight: '700', color: '#1a1a2e' },
  subtitle: { color: '#888', marginBottom: '24px' },
  form: { display: 'flex', flexDirection: 'column', gap: '12px' },
  input: { padding: '10px 14px', borderRadius: '6px', border: '1px solid #ddd', fontSize: '14px', outline: 'none' },
  button: { padding: '12px', background: '#4f46e5', color: '#fff', border: 'none', borderRadius: '6px', fontSize: '15px', cursor: 'pointer', fontWeight: '600' },
  error: { color: '#e53e3e', fontSize: '13px', margin: 0 },
};
