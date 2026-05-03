import axios from 'axios';
import { config } from '../config/env.js';

const pythonApi = axios.create({
  baseURL: config.fastApiUrl,
  timeout: 30000, // 30s default — sync parsing uses dedicated timeout below
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor for logging and FormData handling
pythonApi.interceptors.request.use(
  (config) => {
    console.log(`[Python API] ${config.method.toUpperCase()} ${config.url}`);
    
    // Remove Content-Type for FormData to let axios set proper boundary
    if (config.data instanceof FormData) {
      delete config.headers['Content-Type'];
    }
    
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor for error handling
pythonApi.interceptors.response.use(
  (response) => response,
  (error) => {
    console.error('[Python API Error]', error.response?.data || error.message);
    return Promise.reject(error);
  }
);

// Retry wrapper for resilient API calls
const withRetry = async (fn, maxRetries = 2) => {
  for (let attempt = 1; attempt <= maxRetries; attempt++) {
    try {
      return await fn();
    } catch (error) {
      if (attempt === maxRetries) throw error;
      console.log(`[Python API] Retry ${attempt}/${maxRetries}...`);
      await new Promise(r => setTimeout(r, 1000 * attempt));
    }
  }
};

// ---------------------------------------------------------------------------
// Synchronous parser — fallback only, with increased timeout
// ---------------------------------------------------------------------------
export const callParser = async (fileBuffer, filename) => {
  return withRetry(async () => {
    const formData = new FormData();
    formData.append('file', new Blob([fileBuffer]), filename);
    
    try {
      const response = await pythonApi.post('/parse/', formData, {
        timeout: 120000, // 120s for large PDFs (sync fallback)
      });
      return response.data;
    } catch (error) {
      const detail = error.response?.data?.detail || error.response?.data?.message || error.message;
      throw new Error(`Parser failed: ${detail}`);
    }
  });
};

// ---------------------------------------------------------------------------
// Async parser — preferred for all uploads
// ---------------------------------------------------------------------------
export const callAsyncParser = async (fileBuffer, filename) => {
  return withRetry(async () => {
    const formData = new FormData();
    formData.append('file', new Blob([fileBuffer]), filename);
    const response = await pythonApi.post('/parse/upload-pdf', formData);
    return response.data;
  });
};

export const callParseStatus = async (jobId) => {
  return withRetry(async () => {
    const response = await pythonApi.get(`/parse/status/${jobId}`);
    return response.data;
  });
};

/**
 * Smart parser: uses async upload + polling by default.
 * Falls back to sync parser if async route fails to start.
 *
 * @param {Buffer} fileBuffer
 * @param {string} filename
 * @param {function} onProgress  - optional (progress) => void callback
 * @returns {Promise<object>}    - parsed result with document_id, text, chunks, etc.
 */
export const callSmartParser = async (fileBuffer, filename, onProgress = null) => {
  try {
    // Step 1: Start async job
    const startResult = await callAsyncParser(fileBuffer, filename);
    const jobId = startResult.job_id;
    if (!jobId) throw new Error('No job_id returned from async parser');

    console.log(`[Python API] Async parse job started: ${jobId}`);
    if (onProgress) onProgress(10);

    // Step 2: Poll for completion (max 5 minutes)
    const maxWait = 300_000; // 5 minutes
    const pollInterval = 2_000; // 2 seconds
    const startTime = Date.now();

    while (Date.now() - startTime < maxWait) {
      await new Promise(r => setTimeout(r, pollInterval));

      const status = await callParseStatus(jobId);

      if (status.progress && onProgress) {
        onProgress(status.progress);
      }

      if (status.status === 'completed') {
        console.log(`[Python API] Async parse completed: ${jobId}`);
        if (onProgress) onProgress(100);
        return status.result;
      }

      if (status.status === 'failed') {
        throw new Error(status.error || 'Async parsing failed');
      }
    }

    throw new Error('Async parsing timed out after 5 minutes');
  } catch (asyncError) {
    // Fallback to sync parser
    console.warn(`[Python API] Async parser failed (${asyncError.message}), falling back to sync`);
    if (onProgress) onProgress(20);
    const result = await callParser(fileBuffer, filename);
    if (onProgress) onProgress(100);
    return result;
  }
};

export const callChat = async (query, documentId) => {
  return withRetry(async () => {
    const response = await pythonApi.post('/chat/', {
      query,
      document_id: documentId,
    });
    return response.data;
  });
};

export const callRisk = async (documentId) => {
  return withRetry(async () => {
    const response = await pythonApi.post('/risk/', {
      document_id: documentId,
    });
    return response.data;
  });
};

export const callSimplify = async (text) => {
  try {
    return await withRetry(async () => {
      const response = await pythonApi.post('/simplify/', {
        text,
      });
      return response.data;
    });
  } catch (error) {
    // Log detailed error info
    if (error.response?.status === 422) {
      console.error('[Python API] 422 Validation Error:', error.response?.data);
      console.error('[Python API] Request body was:', { text: text?.substring(0, 100) + '...' });
    }
    
    // Return fallback simplified text (first 500 chars)
    console.warn('[Python API] Simplify failed, returning fallback');
    return {
      simplified: text?.substring(0, 1000) || 'Unable to simplify document. The AI service is temporarily unavailable.',
      original_length: text?.length || 0,
      simplified_length: Math.min(text?.length || 0, 1000),
      fallback: true
    };
  }
};

export const callSearch = async (query, documentId) => {
  return withRetry(async () => {
    const response = await pythonApi.post('/search/', {
      query,
      document_id: documentId,
    });
    return response.data;
  });
};

export const callClause = async (documentId, clauseTypes) => {
  return withRetry(async () => {
    const response = await pythonApi.post('/clause/', {
      document_id: documentId,
      clause_types: clauseTypes,
    });
    return response.data;
  });
};

export const callAnalyzeLaws = async (documentId, text, jurisdiction = null) => {
  return withRetry(async () => {
    const response = await pythonApi.post('/laws/analyze', {
      document_id: documentId,
      text,
      jurisdiction
    });
    return response.data;
  });
};

export const callExtractEntities = async (documentId, text, enrich = true) => {
  return withRetry(async () => {
    const response = await pythonApi.post('/laws/entities', {
      document_id: documentId,
      text,
      enrich
    });
    return response.data;
  });
};

export default pythonApi;
