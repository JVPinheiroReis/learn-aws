import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import { DynamoDBDocumentClient, PutCommand } from "@aws-sdk/lib-dynamodb";
import type { APIGatewayProxyEvent, APIGatewayProxyResult } from "aws-lambda";
import { v4 as uuidv4 } from "uuid";

const client = new DynamoDBClient();
const docClient = DynamoDBDocumentClient.from(client);

type CreateUserRequest = {
	name: string;
	email: string;
	age?: number;
	location?: string;
};

type UserItem = {
	id: string;
	name: string;
	email: string;
	age?: number;
	location?: string;
	created_at: string;
	type: string;
};

const tableName = "DynamoTable";
const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const jsonResponse = (
	statusCode: number,
	body: unknown,
): APIGatewayProxyResult => ({
	statusCode,
	headers: { "Content-Type": "application/json" },
	body: JSON.stringify(body),
});

const validateUser = (
	payload: Record<string, unknown>,
): { data?: CreateUserRequest; errors: string[] } => {
	const errors: string[] = [];

	if (typeof payload.name !== "string" || payload.name.trim().length === 0) {
		errors.push("name is required and must be a non-empty string");
	}

	if (typeof payload.email !== "string" || !emailRegex.test(payload.email.trim())) {
		errors.push("email is required and must be a valid email address");
	}

	if (
		payload.age !== undefined &&
		(typeof payload.age !== "number" ||
			!Number.isInteger(payload.age) ||
			payload.age < 0)
	) {
		errors.push("age must be a non-negative integer");
	}

	if (
		payload.location !== undefined &&
		(typeof payload.location !== "string" ||
			payload.location.trim().length === 0)
	) {
		errors.push("location must be a non-empty string");
	}

	if (errors.length > 0) {
		return { errors };
	}

	return {
		data: {
			name: (payload.name as string).trim(),
			email: (payload.email as string).trim().toLowerCase(),
			...(payload.age !== undefined ? { age: payload.age as number } : {}),
			...(payload.location !== undefined
				? { location: (payload.location as string).trim() }
				: {}),
		},
		errors: [],
	};
};

export const handler = async (
	event: APIGatewayProxyEvent,
): Promise<APIGatewayProxyResult> => {
	if (!event.body) {
		return jsonResponse(400, { error: "Request body is required" });
	}

	let parsed: unknown;
	try {
		parsed = JSON.parse(event.body);
	} catch {
		return jsonResponse(400, { error: "Invalid JSON body" });
	}

	if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
		return jsonResponse(400, { error: "Request body must be a JSON object" });
	}

	const { data, errors } = validateUser(parsed as Record<string, unknown>);
	if (!data) {
		return jsonResponse(400, { errors });
	}

	const user: UserItem = {
		id: uuidv4(),
		...data,
		created_at: new Date().toISOString(),
		type: "USER",
	};

	try {
		await docClient.send(
			new PutCommand({
				TableName: tableName,
				Item: user,
			}),
		);
	} catch (err) {
		console.error("Failed to save user:", err);
		return jsonResponse(500, { error: "Failed to save user" });
	}

	return jsonResponse(201, user);
};
