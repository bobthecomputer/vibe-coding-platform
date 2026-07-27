function asRecord(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function isEmpty(value) {
  return value == null || (typeof value === "string" && value.trim() === "");
}

export function operationFieldLabel(key) {
  const normalized = String(key || "input")
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[-_]+/g, " ");
  return normalized
    .split(/\s+/)
    .filter(Boolean)
    .map(token => `${token.charAt(0).toUpperCase()}${token.slice(1)}`)
    .join(" ") || "Input";
}

export function operationArgumentFields(operation) {
  const schema = asRecord(operation?.inputSchema);
  const properties = asRecord(schema.properties);
  const required = new Set(Array.isArray(schema.required) ? schema.required : []);
  const fields = Object.entries(properties)
    .filter(([, fieldSchema]) => !Object.prototype.hasOwnProperty.call(asRecord(fieldSchema), "const"))
    .map(([key, fieldSchema]) => ({
      key,
      schema: asRecord(fieldSchema),
      required: required.has(key),
    }));
  return {
    required: fields.filter(field => field.required),
    optional: fields.filter(field => !field.required),
  };
}

export function operationInitialArguments(operation) {
  const schema = asRecord(operation?.inputSchema);
  const properties = asRecord(schema.properties);
  const required = new Set(Array.isArray(schema.required) ? schema.required : []);
  return Object.fromEntries(
    Object.entries(properties).flatMap(([key, rawFieldSchema]) => {
      const fieldSchema = asRecord(rawFieldSchema);
      if (Object.prototype.hasOwnProperty.call(fieldSchema, "const")) {
        return [[key, fieldSchema.const]];
      }
      if (Object.prototype.hasOwnProperty.call(fieldSchema, "default")) {
        return [[key, fieldSchema.default]];
      }
      if (required.has(key) && Array.isArray(fieldSchema.enum) && fieldSchema.enum.length) {
        return [[key, fieldSchema.enum[0]]];
      }
      return [];
    }),
  );
}

function coerceValue(key, value, schema) {
  if (schema.type === "boolean") {
    if (value === true || value === "true") return true;
    if (value === false || value === "false") return false;
    throw new Error(`${key} must be true or false.`);
  }
  if (schema.type === "integer" || schema.type === "number") {
    const parsed = Number(value);
    if (!Number.isFinite(parsed) || (schema.type === "integer" && !Number.isInteger(parsed))) {
      throw new Error(`${key} must be ${schema.type === "integer" ? "a whole number" : "a number"}.`);
    }
    if (Number.isFinite(schema.minimum) && parsed < schema.minimum) {
      throw new Error(`${key} must be at least ${schema.minimum}.`);
    }
    if (Number.isFinite(schema.maximum) && parsed > schema.maximum) {
      throw new Error(`${key} must be at most ${schema.maximum}.`);
    }
    return parsed;
  }
  if (schema.type === "array" || schema.type === "object") {
    if (typeof value === "object") {
      if (schema.type === "array" && !Array.isArray(value)) {
        throw new Error(`${key} must be a JSON array.`);
      }
      if (schema.type === "object" && (Array.isArray(value) || value == null)) {
        throw new Error(`${key} must be a JSON object.`);
      }
      return value;
    }
    let parsed;
    try {
      parsed = JSON.parse(String(value));
    } catch {
      throw new Error(`${key} must contain valid JSON.`);
    }
    if (schema.type === "array" && !Array.isArray(parsed)) {
      throw new Error(`${key} must be a JSON array.`);
    }
    if (schema.type === "object" && (Array.isArray(parsed) || parsed == null || typeof parsed !== "object")) {
      throw new Error(`${key} must be a JSON object.`);
    }
    return parsed;
  }
  const text = String(value);
  if (Array.isArray(schema.enum) && !schema.enum.includes(text)) {
    throw new Error(`${key} must be one of the supported values.`);
  }
  if (schema.pattern) {
    let pattern;
    try {
      pattern = new RegExp(schema.pattern);
    } catch {
      pattern = null;
    }
    if (pattern && !pattern.test(text)) {
      throw new Error(`${key} has an unsupported format.`);
    }
  }
  return text;
}

export function validateAndCoerceOperationArguments(operation, values) {
  const schema = asRecord(operation?.inputSchema);
  const properties = asRecord(schema.properties);
  const required = new Set(Array.isArray(schema.required) ? schema.required : []);
  const supplied = asRecord(values);
  const result = {};
  const errors = {};

  for (const [key, rawFieldSchema] of Object.entries(properties)) {
    const fieldSchema = asRecord(rawFieldSchema);
    if (Object.prototype.hasOwnProperty.call(fieldSchema, "const")) {
      result[key] = fieldSchema.const;
      continue;
    }
    const value = supplied[key];
    if (isEmpty(value)) {
      if (required.has(key)) errors[key] = `${key} is required.`;
      continue;
    }
    try {
      result[key] = coerceValue(key, value, fieldSchema);
    } catch (error) {
      errors[key] = String(error?.message || error);
    }
  }

  return {
    ok: Object.keys(errors).length === 0,
    arguments: result,
    errors,
  };
}
