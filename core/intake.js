// Shared by generated n8n workflows. No external modules are required.
function normalizeSubmission(envelope, schema, executionId) {
  const fail = (statusCode, code, details = []) => ({
    statusCode,
    response: { status: 'error', code, ...(details.length ? { details } : {}) },
  });
  const body = envelope.body;
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    return fail(400, 'invalid_body');
  }
  if (envelope.hasBinary) return fail(400, 'files_not_supported');
  const headers = envelope.headers || {};
  const suppliedId = headers['x-submission-id'];
  if (schema.requireId && !suppliedId) return fail(400, 'submission_id_required');
  if (suppliedId !== undefined &&
      (typeof suppliedId !== 'string' || !/^[A-Za-z0-9._:-]{1,128}$/.test(suppliedId))) {
    return fail(400, 'invalid_submission_id');
  }
  if (schema.formId && body._wpcf7 !== undefined &&
      !((typeof body._wpcf7 === 'string' || typeof body._wpcf7 === 'number') &&
        String(body._wpcf7) === schema.formId)) {
    return fail(400, 'form_id_mismatch');
  }
  const fields = Object.create(null);
  const errors = [];
  for (const [name, field] of Object.entries(schema.fields)) {
    let value = Object.prototype.hasOwnProperty.call(body, field.source) ? body[field.source] : undefined;
    if (typeof value === 'string') value = value.trim();
    if (value === undefined || value === null || value === '') {
      if (field.required) errors.push({ field: name, code: 'required' });
      continue;
    }
    let valid = true;
    switch (field.type) {
      case 'string':
        valid = typeof value === 'string' && value.length <= 10000;
        break;
      case 'email':
        valid = typeof value === 'string' && value.length <= 254 &&
          /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
        if (valid) value = value.toLowerCase();
        break;
      case 'number':
        valid = typeof value === 'number' ||
          (typeof value === 'string' && /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/.test(value));
        if (valid) { value = Number(value); valid = Number.isFinite(value); }
        break;
      case 'boolean':
        valid = typeof value === 'boolean' || value === 'true' || value === 'false';
        if (valid && typeof value === 'string') value = value === 'true';
        break;
      default:
        valid = false;
    }
    if (!valid) {
      errors.push({ field: name, code: 'invalid_type' });
    } else if (field.choices && !field.choices.includes(value)) {
      errors.push({ field: name, code: 'invalid_choice' });
    } else {
      fields[name] = value;
    }
  }
  if (errors.length) return fail(422, 'validation_failed', errors);
  const submissionId = suppliedId || `run-${executionId}`;
  return {
    statusCode: 200,
    response: { status: 'validated', submission_id: submissionId },
    lead: {
      submission_id: submissionId,
      site: schema.site,
      ...(schema.formId ? { form_id: schema.formId } : {}),
      received_at: new Date().toISOString(),
      fields,
    },
  };
}

if (typeof module !== 'undefined' && module.exports) module.exports = { normalizeSubmission };
