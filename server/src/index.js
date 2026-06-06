import express from 'express';
import multer from 'multer';
import { randomUUID } from 'crypto';
import { renderJob } from './render/index.js';

const upload = multer({ limits: { fileSize: 50 * 1024 * 1024 } });
const app = express();
const jobs = new Map();
const jobFiles = new Map();

app.post('/export/jobs', upload.fields([{ name: 'manifest' }, { name: 'gpx' }]), async (req, res) => {
  const files = req.files;
  if (!files?.manifest?.[0] || !files?.gpx?.[0]) {
    res.status(400).json({ error: 'manifest and gpx required' });
    return;
  }

  const jobId = randomUUID();
  jobs.set(jobId, { status: 'queued', progress: 0, downloadUrl: null, error: null });
  res.status(201).json({ jobId, status: 'queued' });

  const job = jobs.get(jobId);
  job.status = 'running';
  try {
    const manifest = JSON.parse(files.manifest[0].buffer.toString());
    const result = await renderJob(manifest, files.gpx[0].buffer, (p) => {
      job.progress = p;
    });
    job.status = 'done';
    job.progress = 100;
    job.downloadUrl = `/export/jobs/${jobId}/download`;
    jobFiles.set(jobId, result);
  } catch (e) {
    job.status = 'error';
    job.error = e instanceof Error ? e.message : 'Render failed';
  }
});

app.get('/export/jobs/:jobId', (req, res) => {
  const job = jobs.get(req.params.jobId);
  if (!job) {
    res.status(404).json({ error: 'Not found' });
    return;
  }
  res.json({ jobId: req.params.jobId, ...job });
});

app.get('/export/jobs/:jobId/download', (req, res) => {
  const file = jobFiles.get(req.params.jobId);
  if (!file) {
    res.status(404).send('Not ready');
    return;
  }
  res.type('video/mp4').send(file);
});

const port = Number(process.env.PORT) || 3001;
app.listen(port, () => {
  console.log(`Export API listening on http://localhost:${port}`);
});
