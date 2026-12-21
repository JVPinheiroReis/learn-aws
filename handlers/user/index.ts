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

export const handler = async (
	event: APIGatewayProxyEvent,
): Promise<APIGatewayProxyResult> => {
	const user: UserItem = {
		id: uuidv4(),
		name: "Test User",
		email: "test@example.com",
		age: 25,
		location: "Sao Paulo",
		created_at: new Date().toISOString(),
		type: "USER",
	};

	const tableName = "DynamoTable";

	const command = new PutCommand({
		TableName: tableName,
		Item: user,
	});

	const res = await docClient.send(command);

	return {
		statusCode: 201,
		body: JSON.stringify(res),
	};
};
