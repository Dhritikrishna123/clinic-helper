{
  "realm": "platform-local",
  "enabled": true,
  "displayName": "Platform access",
  "sslRequired": "external",
  "registrationAllowed": false,
  "loginWithEmailAllowed": true,
  "duplicateEmailsAllowed": false,
  "resetPasswordAllowed": false,
  "defaultSignatureAlgorithm": "RS256",
  "ssoSessionIdleTimeout": 900,
  "ssoSessionMaxLifespan": 28800,
  "clients": [
    {
      "clientId": "platform-web",
      "name": "Clinic Platform Web (Local Dev)",
      "enabled": true,
      "protocol": "openid-connect",
      "publicClient": false,
      "secret": "__PLATFORM_CLIENT_SECRET__",
      "standardFlowEnabled": true,
      "implicitFlowEnabled": false,
      "directAccessGrantsEnabled": false,
      "serviceAccountsEnabled": false,
      "redirectUris": [
        "http://localhost:3000/api/v1/auth/callback"
      ],
      "webOrigins": [
        "http://localhost:3000"
      ],
      "attributes": {
        "pkce.code.challenge.method": "S256",
        "post.logout.redirect.uris": "http://localhost:3000/en"
      },
      "defaultClientScopes": [
        "basic"
      ],
      "protocolMappers": [
        {
          "name": "Authentication methods",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-amr-mapper",
          "config": {
            "id.token.claim": "true",
            "access.token.claim": "false"
          }
        }
      ],
      "optionalClientScopes": [
        "desk-passkey",
        "desk-password"
      ]
    }
  ],
  "users": [
    {
      "id": "10000000-0000-4000-8000-000000000001",
      "username": "op.local",
      "email": "op.local@clinic.invalid",
      "emailVerified": true,
      "firstName": "Platform",
      "lastName": "Operator",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ],
      "realmRoles": [
        "passkey-required"
      ],
      "requiredActions": [
        "webauthn-register-passwordless"
      ]
    }
  ],
  "webAuthnPolicyUserVerificationRequirement": "required",
  "webAuthnPolicyRpId": "localhost",
  "browserFlow": "Clinic sign in",
  "authenticatorConfig": [
    {
      "alias": "pwd",
      "config": {
        "default.reference.value": "pwd",
        "default.reference.maxAge": "300"
      }
    },
    {
      "alias": "passkey",
      "config": {
        "default.reference.value": "passkey",
        "default.reference.maxAge": "300"
      }
    },
    {
      "alias": "otp",
      "config": {
        "default.reference.value": "otp",
        "default.reference.maxAge": "300"
      }
    },
    {
      "alias": "desk-passkey",
      "config": {
        "client_scope": "desk-passkey",
        "negate": "false"
      }
    },
    {
      "alias": "desk-password",
      "config": {
        "client_scope": "desk-password",
        "negate": "false"
      }
    }
  ],
  "authenticationFlows": [
    {
      "alias": "Clinic sign in",
      "providerId": "basic-flow",
      "topLevel": true,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "flowAlias": "desk-passkey",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 10
        },
        {
          "flowAlias": "desk-password",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 20
        }
      ]
    },
    {
      "alias": "desk-passkey",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-client-scope",
          "authenticatorConfig": "desk-passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "userSetupAllowed": true
        },
        {
          "authenticator": "webauthn-authenticator-passwordless",
          "authenticatorConfig": "passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20,
          "userSetupAllowed": true
        }
      ]
    },
    {
      "alias": "desk-password",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-client-scope",
          "authenticatorConfig": "desk-password",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "userSetupAllowed": true
        },
        {
          "authenticator": "auth-username-password-form",
          "authenticatorConfig": "pwd",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20,
          "userSetupAllowed": true
        },
        {
          "flowAlias": "Verify existing key",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 30
        }
      ]
    },
    {
      "alias": "Verify existing key",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-user-configured",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10
        },
        {
          "authenticator": "webauthn-authenticator-passwordless",
          "authenticatorConfig": "passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 30,
          "userSetupAllowed": true
        }
      ]
    }
  ],
  "loginTheme": "clinic",
  "webAuthnPolicyPasswordlessRpId": "localhost",
  "webAuthnPolicyPasswordlessRpEntityName": "Clinic Desk",
  "webAuthnPolicyPasswordlessResidentKey": "required",
  "webAuthnPolicyPasswordlessUserVerificationRequirement": "required",
  "clientScopes": [
    {
      "name": "desk-passkey",
      "protocol": "openid-connect",
      "attributes": {
        "include.in.token.scope": "true"
      }
    },
    {
      "name": "desk-password",
      "protocol": "openid-connect",
      "attributes": {
        "include.in.token.scope": "true"
      }
    },
    {
      "name": "basic",
      "protocol": "openid-connect",
      "protocolMappers": [
        {
          "name": "auth_time",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-usersessionmodel-note-mapper",
          "config": {
            "user.session.note": "AUTH_TIME",
            "id.token.claim": "true",
            "claim.name": "auth_time",
            "jsonType.label": "long"
          }
        },
        {
          "name": "sub",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-sub-mapper",
          "config": {
            "access.token.claim": "true",
            "introspection.token.claim": "true"
          }
        }
      ]
    }
  ],
  "roles": {
    "realm": [
      {
        "name": "passkey-required"
      }
    ]
  }
}
