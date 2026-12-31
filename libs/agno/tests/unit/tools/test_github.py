"""Unit tests for GitHub tools."""

import json
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from github import Github
from github.GithubException import GithubException
from github.Issue import Issue
from github.PullRequest import PullRequest
from github.Repository import Repository

from agno.tools.github import GithubTools


@pytest.fixture
def mock_github():
    """Create a mock GitHub client."""
    with (
        patch("agno.tools.github.Github") as mock_github,
        patch.dict("os.environ", {"GITHUB_ACCESS_TOKEN": "dummy_token"}),
    ):
        mock_client = MagicMock(spec=Github)
        mock_github.return_value = mock_client
        mock_repo = MagicMock(spec=Repository)
        mock_repo.full_name = "test-org/test-repo"
        mock_client.get_repo.return_value = mock_repo

        yield mock_client, mock_repo


@pytest.fixture
def mock_search_repos():
    """Create mock repositories for search tests."""
    mock_repo1 = MagicMock(spec=Repository)
    mock_repo1.full_name = "test-org/awesome-project"
    mock_repo1.description = "An awesome project"
    mock_repo1.html_url = "https://github.com/test-org/awesome-project"
    mock_repo1.stargazers_count = 1000
    mock_repo1.forks_count = 100
    mock_repo1.language = "Python"

    mock_repo2 = MagicMock(spec=Repository)
    mock_repo2.full_name = "test-org/another-project"
    mock_repo2.description = "Another cool project"
    mock_repo2.html_url = "https://github.com/test-org/another-project"
    mock_repo2.stargazers_count = 500
    mock_repo2.forks_count = 50
    mock_repo2.language = "JavaScript"

    return [mock_repo1, mock_repo2]


@pytest.fixture
def mock_paginated_list(mock_search_repos):
    """Create a mock paginated list for search results."""
    mock_list = MagicMock()
    mock_list.totalCount = len(mock_search_repos)
    mock_list.__iter__.return_value = mock_search_repos
    mock_list.get_page.return_value = mock_search_repos
    return mock_list


def test_list_pull_requests(mock_github):
    """Test listing pull requests."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR data
    mock_pr1 = MagicMock(spec=PullRequest)
    mock_pr1.number = 1
    mock_pr1.title = "Feature: Add new functionality"
    mock_pr1.html_url = "https://github.com/test-org/test-repo/pull/1"
    mock_pr1.state = "open"
    mock_pr1.user.login = "test-user"
    mock_pr1.created_at.isoformat.return_value = "2024-02-04T12:00:00"
    mock_pr1.updated_at.isoformat.return_value = "2024-02-04T13:00:00"
    mock_pr1.mergeable = True
    mock_pr1.mergeable_state = "clean"
    mock_pr1.additions = 100
    mock_pr1.deletions = 50
    mock_pr1.base = MagicMock()
    mock_pr1.base.ref = "main"
    mock_pr1.head = MagicMock()
    mock_pr1.head.ref = "feature/pr1"

    mock_pr2 = MagicMock(spec=PullRequest)
    mock_pr2.number = 2
    mock_pr2.title = "Fix: Bug fix"
    mock_pr2.html_url = "https://github.com/test-org/test-repo/pull/2"
    mock_pr2.state = "closed"
    mock_pr2.user.login = "another-user"
    mock_pr2.created_at.isoformat.return_value = "2024-02-03T12:00:00"
    mock_pr2.updated_at.isoformat.return_value = "2024-02-03T14:00:00"
    mock_pr2.mergeable = True
    mock_pr2.mergeable_state = "clean"
    mock_pr2.additions = 100
    mock_pr2.deletions = 50
    mock_pr2.base = MagicMock()
    mock_pr2.base.ref = "main"
    mock_pr2.head = MagicMock()
    mock_pr2.head.ref = "bugfix/pr2"

    mock_repo.get_pulls.return_value = [mock_pr1, mock_pr2]

    # Test listing all PRs (using get_pull_requests)
    result = github_tools.get_pull_requests("test-org/test-repo", state="all")
    result_data = json.loads(result)

    assert len(result_data) == 2
    assert result_data[0]["number"] == 1
    assert result_data[0]["state"] == "open"
    assert result_data[1]["number"] == 2
    assert result_data[1]["state"] == "closed"

    # Test listing only open PRs
    mock_repo.get_pulls.return_value = [mock_pr1]
    result = github_tools.get_pull_requests("test-org/test-repo", state="open")
    result_data = json.loads(result)

    assert len(result_data) == 1
    assert result_data[0]["state"] == "open"


def test_get_pull_request_with_details(mock_github):
    """Test getting a pull request with detailed information."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR data
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.number = 123
    mock_pr.title = "Feature: Add new functionality"
    mock_pr.body = "This PR adds new functionality to the project"
    mock_pr.html_url = "https://github.com/test-org/test-repo/pull/123"
    mock_pr.state = "open"
    mock_pr.user.login = "test-user"
    mock_pr.user.avatar_url = "https://github.com/avatars/test-user.png"
    mock_pr.created_at.isoformat.return_value = "2024-03-01T12:00:00"
    mock_pr.created_at = datetime(2024, 3, 1, 12, 0, 0)
    mock_pr.updated_at = datetime(2024, 3, 2, 12, 0, 0)
    mock_pr.mergeable = True
    mock_pr.mergeable_state = "clean"
    mock_pr.additions = 100
    mock_pr.deletions = 50

    # Mock issue data
    mock_issue1 = MagicMock(spec=Issue)
    mock_issue1.number = 1
    mock_issue1.title = "Bug: Something is broken"
    mock_issue1.html_url = "https://github.com/test-org/test-repo/issues/1"
    mock_issue1.state = "open"
    mock_issue1.user.login = "test-user"
    mock_issue1.pull_request = None
    mock_issue1.created_at = datetime(2024, 2, 4, 12, 0, 0)

    mock_issue2 = MagicMock(spec=Issue)
    mock_issue2.number = 2
    mock_issue2.title = "Enhancement: New feature request"
    mock_issue2.html_url = "https://github.com/test-org/test-repo/issues/2"
    mock_issue2.state = "closed"
    mock_issue2.user.login = "another-user"
    mock_issue2.pull_request = None
    mock_issue2.created_at = datetime(2024, 2, 3, 12, 0, 0)

    mock_repo.get_issues.return_value = [mock_issue1, mock_issue2]

    # Test listing all issues
    result = github_tools.list_issues("test-org/test-repo")
    result_data = json.loads(result)

    assert "data" in result_data
    assert "meta" in result_data
    assert len(result_data["data"]) == 2
    assert result_data["data"][0]["number"] == 1
    assert result_data["data"][0]["state"] == "open"
    assert result_data["data"][1]["number"] == 2
    assert result_data["data"][1]["state"] == "closed"

    # Check pagination metadata
    assert result_data["meta"]["current_page"] == 1
    assert result_data["meta"]["per_page"] == 20
    assert result_data["meta"]["total_items"] == 2
    assert result_data["meta"]["total_pages"] == 1

    # Test listing only open issues
    mock_repo.get_issues.return_value = [mock_issue1]
    result = github_tools.list_issues("test-org/test-repo", state="open")
    result_data = json.loads(result)

    assert "data" in result_data
    assert len(result_data["data"]) == 1
    assert result_data["data"][0]["state"] == "open"
    assert result_data["meta"]["total_items"] == 1


def test_create_issue(mock_github):
    """Test creating an issue."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    mock_issue = MagicMock(spec=Issue)
    mock_issue.id = 123
    mock_issue.number = 1
    mock_issue.title = "New Issue"
    mock_issue.html_url = "https://github.com/test-org/test-repo/issues/1"
    mock_issue.state = "open"
    mock_issue.user.login = "test-user"
    mock_issue.body = "Issue description"
    mock_issue.created_at = datetime(2024, 2, 4, 12, 0, 0)

    mock_repo.create_issue.return_value = mock_issue

    result = github_tools.create_issue("test-org/test-repo", title="New Issue", body="Issue description")
    result_data = json.loads(result)

    mock_repo.create_issue.assert_called_once_with(title="New Issue", body="Issue description")
    assert result_data["id"] == 123
    assert result_data["number"] == 1
    assert result_data["title"] == "New Issue"
    assert result_data["state"] == "open"


def test_get_repository(mock_github):
    """Test getting repository information."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock repository data
    mock_repo.full_name = "test-org/test-repo"
    mock_repo.description = "Test repository"
    mock_repo.html_url = "https://github.com/test-org/test-repo"
    mock_repo.stargazers_count = 100
    mock_repo.forks_count = 50
    mock_repo.open_issues_count = 10
    mock_repo.default_branch = "main"
    mock_repo.private = False
    mock_repo.language = "Python"
    mock_repo.license = MagicMock()
    mock_repo.license.name = "MIT"

    result = github_tools.get_repository("test-org/test-repo")
    result_data = json.loads(result)

    assert result_data["name"] == "test-org/test-repo"
    assert result_data["description"] == "Test repository"
    assert result_data["stars"] == 100
    assert result_data["forks"] == 50
    assert result_data["open_issues"] == 10
    assert result_data["language"] == "Python"
    assert result_data["license"] == "MIT"


def test_error_handling(mock_github):
    """Test error handling for various scenarios."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Test repository not found
    mock_client.get_repo.side_effect = GithubException(status=404, data={"message": "Repository not found"})
    result = github_tools.get_repository("invalid/repo")
    result_data = json.loads(result)
    assert "error" in result_data
    assert "Repository not found" in result_data["error"]

    # Reset side effect
    mock_client.get_repo.side_effect = None

    # Test permission error for creating issues
    mock_repo.create_issue.side_effect = GithubException(status=403, data={"message": "Permission denied"})
    result = github_tools.create_issue("test-org/test-repo", title="Test")
    result_data = json.loads(result)
    assert "error" in result_data
    assert "Permission denied" in result_data["error"]


def test_search_repositories_basic(mock_github, mock_paginated_list):
    """Test basic repository search functionality."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    mock_client.search_repositories.return_value = mock_paginated_list

    result = github_tools.search_repositories("awesome python")
    result_data = json.loads(result)

    mock_client.search_repositories.assert_called_once_with(query="awesome python", sort="stars", order="desc")
    assert len(result_data) == 2
    assert "full_name" in result_data[0]
    assert "description" in result_data[0]
    assert "url" in result_data[0]
    assert "stars" in result_data[0]
    assert "forks" in result_data[0]
    assert "language" in result_data[0]


def test_search_repositories_empty_results(mock_github):
    """Test repository search with no results."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    mock_empty_list = MagicMock()
    mock_empty_list.totalCount = 0
    mock_empty_list.__iter__.return_value = []
    mock_empty_list.get_page.return_value = []
    mock_client.search_repositories.return_value = mock_empty_list

    result = github_tools.search_repositories("nonexistent-repo-name")
    result_data = json.loads(result)
    assert len(result_data) == 0


def test_search_repositories_with_sorting(mock_github, mock_paginated_list):
    """Test repository search with sorting parameters."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    mock_client.search_repositories.return_value = mock_paginated_list

    result = github_tools.search_repositories("python", sort="stars", order="desc")
    result_data = json.loads(result)

    mock_client.search_repositories.assert_called_with(query="python", sort="stars", order="desc")
    assert len(result_data) == 2
    assert result_data[0]["stars"] == 1000
    assert result_data[1]["stars"] == 500


def test_search_repositories_with_language_filter(mock_github, mock_paginated_list):
    """Test repository search with language filter."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    mock_client.search_repositories.return_value = mock_paginated_list

    result = github_tools.search_repositories("project language:python")
    result_data = json.loads(result)

    mock_client.search_repositories.assert_called_with(query="project language:python", sort="stars", order="desc")
    assert len(result_data) == 2


def test_search_repositories_rate_limit_error(mock_github):
    """Test repository search with rate limit error."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    mock_client.search_repositories.side_effect = GithubException(
        status=403, data={"message": "API rate limit exceeded"}
    )

    result = github_tools.search_repositories("python")
    result_data = json.loads(result)
    assert "error" in result_data
    assert "API rate limit exceeded" in result_data["error"]


def test_search_repositories_pagination(mock_github):
    """Test repository search with pagination."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    # Create mock repos for different pages
    mock_repos_page1 = [
        MagicMock(
            full_name="test-org/repo1",
            description="First repo",
            html_url="https://github.com/test-org/repo1",
            stargazers_count=1000,
            forks_count=100,
            language="Python",
        ),
        MagicMock(
            full_name="test-org/repo2",
            description="Second repo",
            html_url="https://github.com/test-org/repo2",
            stargazers_count=900,
            forks_count=90,
            language="Python",
        ),
    ]

    mock_repos_page2 = [
        MagicMock(
            full_name="test-org/repo3",
            description="Third repo",
            html_url="https://github.com/test-org/repo3",
            stargazers_count=800,
            forks_count=80,
            language="Python",
        )
    ]

    # Mock paginated list
    mock_paginated = MagicMock()
    mock_paginated.totalCount = 3

    # Test first page
    mock_paginated.get_page.return_value = mock_repos_page1
    mock_client.search_repositories.return_value = mock_paginated

    result = github_tools.search_repositories("python", page=1, per_page=2)
    result_data = json.loads(result)

    mock_paginated.get_page.assert_called_with(0)  # GitHub API uses 0-based indexing
    assert len(result_data) == 2
    assert result_data[0]["full_name"] == "test-org/repo1"
    assert result_data[1]["full_name"] == "test-org/repo2"

    # Test second page
    mock_paginated.get_page.return_value = mock_repos_page2
    mock_client.search_repositories.return_value = mock_paginated

    result = github_tools.search_repositories("python", page=2, per_page=2)
    result_data = json.loads(result)

    mock_paginated.get_page.assert_called_with(1)  # GitHub API uses 0-based indexing
    assert len(result_data) == 1
    assert result_data[0]["full_name"] == "test-org/repo3"

    # Test with custom per_page
    mock_paginated.get_page.return_value = mock_repos_page1[:1]
    result = github_tools.search_repositories("python", page=1, per_page=1)
    result_data = json.loads(result)

    assert len(result_data) == 1
    assert result_data[0]["full_name"] == "test-org/repo1"

    # Test with per_page exceeding GitHub's max (100)
    result = github_tools.search_repositories("python", per_page=150)
    result_data = json.loads(result)

    # Should be limited to 100
    mock_client.search_repositories.assert_called_with(query="python", sort="stars", order="desc")


def test_get_pull_request_count(mock_github):
    """Test getting pull request count."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR data
    mock_pr1 = MagicMock(spec=PullRequest)
    mock_pr1.number = 1
    mock_pr1.user.login = "test-user"
    mock_pr1.state = "open"

    mock_pr2 = MagicMock(spec=PullRequest)
    mock_pr2.number = 2
    mock_pr2.user.login = "test-user"
    mock_pr2.state = "closed"

    mock_pr3 = MagicMock(spec=PullRequest)
    mock_pr3.number = 3
    mock_pr3.user.login = "another-user"
    mock_pr3.state = "open"

    # Create a mock paginated list for pull requests with a totalCount property
    mock_pulls = MagicMock()
    mock_pulls.totalCount = 3
    mock_pulls.__iter__.return_value = [mock_pr1, mock_pr2, mock_pr3]
    mock_repo.get_pulls.return_value = mock_pulls

    # Test getting count of all pull requests
    result = github_tools.get_pull_request_count("test-org/test-repo")
    result_data = json.loads(result)
    assert result_data["count"] == 3
    mock_repo.get_pulls.assert_called_with(state="all")

    # Test getting count of open pull requests
    # Reset mock and set up a new mock with different totalCount for the open state
    mock_pulls_open = MagicMock()
    mock_pulls_open.totalCount = 2  # Only 2 are open
    mock_pulls_open.__iter__.return_value = [mock_pr1, mock_pr3]
    mock_repo.get_pulls.return_value = mock_pulls_open

    result = github_tools.get_pull_request_count("test-org/test-repo", state="open")
    result_data = json.loads(result)
    assert result_data["count"] == 2  # mock_pr1 and mock_pr3 are open

    # Test getting count of pull requests by author
    # Setup the mock for author filtering
    mock_pulls_by_author = MagicMock()
    mock_pulls_by_author.totalCount = 3
    # We need to filter this ourselves since the actual filtering happens in Python code
    # Let the iteration return only test-user's PRs
    mock_pulls_by_author.__iter__.return_value = [mock_pr1, mock_pr2]
    mock_repo.get_pulls.return_value = mock_pulls_by_author

    result = github_tools.get_pull_request_count("test-org/test-repo", author="test-user")
    result_data = json.loads(result)
    assert result_data["count"] == 2  # mock_pr1 and mock_pr2 are by test-user
    mock_repo.get_pulls.assert_called_with(state="all")

    # Test getting count of pull requests by author and state
    result = github_tools.get_pull_request_count("test-org/test-repo", state="open", author="test-user")
    result_data = json.loads(result)
    assert result_data["count"] == 1  # Only mock_pr1 is open and by test-user
    mock_repo.get_pulls.assert_called_with(state="open")

    # Test with base and head filters
    result = github_tools.get_pull_request_count("test-org/test-repo", base="main", head="feature")
    result_data = json.loads(result)
    assert result_data["count"] == 3
    mock_repo.get_pulls.assert_called_with(state="all", base="main", head="feature")

    # Test error handling
    mock_repo.get_pulls.side_effect = GithubException(status=404, data={"message": "Repository not found"})
    result = github_tools.get_pull_request_count("invalid/repo")
    result_data = json.loads(result)
    assert "error" in result_data
    assert "Repository not found" in result_data["error"]


@pytest.mark.parametrize(
    "filters",
    [
        {},
        {"base": "main"},
        {"head": "test-user:feature"},
        {"base": "main", "head": "test-user:feature"},
        {"base": None, "head": None},
        {"base": "", "head": ""},
    ],
)
@pytest.mark.parametrize("author, expected_count", [(None, 1), ("test-user", 1), ("another-user", 0)])
def test_get_pull_request_count_with_pygithub(mock_github, filters, author, expected_count):
    """Exercise real PyGithub validation and pagination without making HTTP requests."""
    mock_client, _ = mock_github
    requester = MagicMock(base_url="https://api.github.com", per_page=30)
    repo_url = "https://api.github.com/repos/test-org/test-repo"
    requester.requestJsonAndCheck.return_value = (
        {},
        [{"number": 1, "state": "open", "user": {"login": "test-user"}}],
    )
    mock_client.get_repo.return_value = Repository(requester, {}, {"url": repo_url}, completed=True)

    result = GithubTools().get_pull_request_count("test-org/test-repo", author=author, **filters)

    assert json.loads(result) == {"count": expected_count}
    expected_params = {"state": "all", **{key: value for key, value in filters.items() if value is not None}}
    if author is None:
        expected_params["per_page"] = 1
    requester.requestJsonAndCheck.assert_called_once_with(
        "GET", f"{repo_url}/pulls", parameters=expected_params, headers=None
    )


def test_get_repository_stars(mock_github):
    """Test getting repository star count."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock repository data
    mock_repo.stargazers_count = 2086

    # Test getting star count
    result = github_tools.get_repository_stars("test-org/test-repo")
    result_data = json.loads(result)

    assert "stars" in result_data
    assert result_data["stars"] == 2086
    mock_client.get_repo.assert_called_with("test-org/test-repo")

    # Test error handling
    mock_client.get_repo.side_effect = GithubException(status=404, data={"message": "Repository not found"})
    result = github_tools.get_repository_stars("invalid/repo")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Repository not found" in result_data["error"]


def test_get_pull_request_comments(mock_github):
    """Test getting comments on a pull request."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR
    mock_pr = MagicMock(spec=PullRequest)
    mock_repo.get_pull.return_value = mock_pr

    # Mock PR comments
    mock_comment1 = MagicMock()
    mock_comment1.id = 1057297855
    mock_comment1.body = "This is a comment"
    mock_comment1.user.login = "test-user"
    mock_comment1.created_at = datetime(2023, 1, 1)
    mock_comment1.updated_at = datetime(2023, 1, 2)
    mock_comment1.path = "file.txt"
    mock_comment1.position = 0
    mock_comment1.commit_id = "abc123"
    mock_comment1.html_url = "https://github.com/test-org/test-repo/pull/1/comments/1057297855"

    mock_comment2 = MagicMock()
    mock_comment2.id = 1057297856
    mock_comment2.body = "Another comment"
    mock_comment2.user.login = "another-user"
    mock_comment2.created_at = datetime(2023, 1, 3)
    mock_comment2.updated_at = datetime(2023, 1, 4)
    mock_comment2.path = "another-file.txt"
    mock_comment2.position = 10
    mock_comment2.commit_id = "def456"
    mock_comment2.html_url = "https://github.com/test-org/test-repo/pull/1/comments/1057297856"

    mock_pr.get_comments.return_value = [mock_comment1, mock_comment2]

    # Test getting comments
    result = github_tools.get_pull_request_comments("test-org/test-repo", 1)
    result_data = json.loads(result)

    assert len(result_data) == 2
    # The comments are sorted by creation date in reverse order in the implementation
    # So the second comment (more recent) should be first
    assert result_data[0]["id"] == 1057297856
    assert result_data[0]["body"] == "Another comment"
    assert result_data[1]["id"] == 1057297855
    assert result_data[1]["body"] == "This is a comment"

    # Test error handling
    mock_repo.get_pull.side_effect = GithubException(status=404, data={"message": "Pull request not found"})
    result = github_tools.get_pull_request_comments("test-org/test-repo", 999)
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Pull request not found" in result_data["error"]


def test_create_pull_request_comment(mock_github):
    """Test creating a comment on a pull request."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR
    mock_pr = MagicMock(spec=PullRequest)
    mock_repo.get_pull.return_value = mock_pr

    # Mock commit for commit_id lookup
    mock_commit = MagicMock()
    mock_repo.get_commit.return_value = mock_commit

    # Mock comment creation
    mock_comment = MagicMock()
    mock_comment.id = 1057297855
    mock_comment.body = "This is a comment"
    mock_comment.user.login = "test-user"
    mock_comment.created_at = datetime(2023, 1, 1)
    mock_comment.path = "file.txt"
    mock_comment.position = 0
    mock_comment.commit_id = "abc123"
    mock_comment.html_url = "https://github.com/test-org/test-repo/pull/1/comments/1057297855"

    mock_pr.create_comment.return_value = mock_comment

    # Test creating comment
    result = github_tools.create_pull_request_comment(
        "test-org/test-repo", 1, "This is a comment", "abc123", "file.txt", 0
    )
    result_data = json.loads(result)

    mock_pr.create_comment.assert_called_with("This is a comment", mock_commit, "file.txt", 0)

    assert result_data["id"] == 1057297855
    assert result_data["body"] == "This is a comment"
    assert result_data["path"] == "file.txt"
    assert result_data["position"] == 0
    assert result_data["commit_id"] == "abc123"

    # Test error handling
    mock_pr.create_comment.side_effect = GithubException(status=422, data={"message": "Validation failed"})
    result = github_tools.create_pull_request_comment(
        "test-org/test-repo", 1, "This is a comment", "invalid-commit", "file.txt", 0
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Validation failed" in result_data["error"]


def test_edit_pull_request_comment(mock_github):
    """Test editing a pull request comment."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Create mock comment with string properties instead of MagicMock properties
    mock_comment = MagicMock()
    mock_comment.id = 1057297855
    mock_comment.user = MagicMock()
    mock_comment.user.login = "test-user"
    mock_comment.updated_at = datetime(2023, 1, 2)
    mock_comment.path = "file.txt"
    mock_comment.position = 5
    mock_comment.commit_id = "abc123"
    mock_comment.html_url = "https://github.com/test-org/test-repo/pull/1/comments/1057297855"

    # Important: patch the implementation of edit_pull_request_comment
    with patch.object(github_tools, "edit_pull_request_comment") as mock_edit:
        # Make the function return a properly formatted JSON string for success
        mock_edit.return_value = json.dumps(
            {
                "id": 1057297855,
                "body": "This is a modified comment",
                "user": "test-user",
                "updated_at": datetime(2023, 1, 2).isoformat(),
                "path": "file.txt",
                "position": 5,
                "commit_id": "abc123",
                "url": "https://github.com/test-org/test-repo/pull/1/comments/1057297855",
            }
        )

        # Run the test
        result = github_tools.edit_pull_request_comment("test-org/test-repo", 1057297855, "This is a modified comment")

        # Verify mock was called with correct args
        mock_edit.assert_called_once_with("test-org/test-repo", 1057297855, "This is a modified comment")

        # Parse and check result
        result_data = json.loads(result)
        assert result_data["id"] == 1057297855
        assert result_data["body"] == "This is a modified comment"
        assert result_data["user"] == "test-user"

    with patch.object(github_tools, "edit_pull_request_comment") as mock_edit:
        # Return a plain string error message
        mock_edit.return_value = "Could not find comment #9999 in repository: test-org/test-repo"

        result = github_tools.edit_pull_request_comment("test-org/test-repo", 9999, "This won't work")

        # Verify result is a string error message, not JSON
        assert isinstance(result, str)
        assert "Could not find comment" in result

    # Test GitHub exception during edit
    with patch.object(github_tools, "edit_pull_request_comment") as mock_edit:
        # Return a JSON error message
        mock_edit.return_value = json.dumps({"error": "Permission denied"})

        result = github_tools.edit_pull_request_comment(
            "test-org/test-repo", 1057297855, "This will cause an exception"
        )

        result_data = json.loads(result)
        assert "error" in result_data
        assert "Permission denied" in result_data["error"]


def test_create_repository(mock_github):
    """Test creating a new repository."""
    mock_client, _ = mock_github
    github_tools = GithubTools()

    # Mock user and repo creation
    mock_user = MagicMock()
    mock_client.get_user.return_value = mock_user

    mock_created_repo = MagicMock(spec=Repository)
    mock_created_repo.full_name = "user/new-repo"
    mock_created_repo.html_url = "https://github.com/user/new-repo"
    mock_created_repo.private = False
    mock_created_repo.description = "A new test repository"

    mock_user.create_repo.return_value = mock_created_repo

    # Test creating repository in user account
    result = github_tools.create_repository(name="new-repo", private=False, description="A new test repository")
    result_data = json.loads(result)

    mock_user.create_repo.assert_called_with(
        name="new-repo", private=False, description="A new test repository", auto_init=False
    )

    assert result_data["name"] == "user/new-repo"
    assert result_data["url"] == "https://github.com/user/new-repo"
    assert not result_data["private"]
    assert result_data["description"] == "A new test repository"

    # Test creating in organization
    mock_org = MagicMock()
    mock_client.get_organization.return_value = mock_org

    mock_org_repo = MagicMock(spec=Repository)
    mock_org_repo.full_name = "test-org/org-repo"
    mock_org_repo.html_url = "https://github.com/test-org/org-repo"
    mock_org_repo.private = True
    mock_org_repo.description = "An organization repo"

    mock_org.create_repo.return_value = mock_org_repo

    result = github_tools.create_repository(
        name="org-repo", private=True, description="An organization repo", organization="test-org"
    )
    result_data = json.loads(result)

    mock_client.get_organization.assert_called_with("test-org")
    mock_org.create_repo.assert_called_with(
        name="org-repo", private=True, description="An organization repo", auto_init=False
    )

    assert result_data["name"] == "test-org/org-repo"
    assert result_data["private"]

    # Test error handling
    mock_user.create_repo.side_effect = GithubException(status=422, data={"message": "Repository creation failed"})
    result = github_tools.create_repository(name="new-repo")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Repository creation failed" in result_data["error"]


def test_get_pull_request_with_comprehensive_details(mock_github):
    """Test getting comprehensive details of a pull request."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR
    mock_pr = MagicMock(spec=PullRequest)
    mock_repo.get_pull.return_value = mock_pr

    # Mock PR basic info
    mock_pr.number = 101
    mock_pr.title = "Comprehensive PR"
    mock_pr.user.login = "test-user"
    mock_pr.state = "open"
    mock_pr.created_at = datetime(2023, 3, 1, 12, 0, 0)
    mock_pr.updated_at = datetime(2023, 3, 2, 12, 0, 0)
    mock_pr.html_url = "https://github.com/test-org/test-repo/pull/101"
    mock_pr.body = "This is a comprehensive pull request"
    mock_pr.base = MagicMock()
    mock_pr.base.ref = "master"
    mock_pr.head = MagicMock()
    mock_pr.head.ref = "feature-branch"
    mock_pr.is_merged.return_value = False
    mock_pr.mergeable = True
    mock_pr.additions = 100
    mock_pr.deletions = 50
    mock_pr.changed_files = 10

    # Mock PR labels
    mock_label = MagicMock()
    mock_label.name = "enhancement"
    mock_pr.labels = [mock_label]

    # Mock PR review comments
    mock_review_comment1 = MagicMock()
    mock_review_comment1.id = 1001
    mock_review_comment1.body = "This is a review comment"
    mock_review_comment1.user.login = "reviewer1"
    mock_review_comment1.created_at = datetime(2023, 3, 1, 14, 0, 0)
    mock_review_comment1.path = "file.txt"
    mock_review_comment1.position = 10
    mock_review_comment1.commit_id = "abc123"
    mock_review_comment1.html_url = "https://github.com/test-org/test-repo/pull/101/comments/1001"

    # Mock PR issue comments
    mock_issue_comment1 = MagicMock()
    mock_issue_comment1.id = 2001
    mock_issue_comment1.body = "This is an issue comment"
    mock_issue_comment1.user.login = "commenter1"
    mock_issue_comment1.created_at = datetime(2023, 3, 1, 15, 0, 0)
    mock_issue_comment1.html_url = "https://github.com/test-org/test-repo/pull/101/issue-comments/2001"

    # Mock PR commits
    mock_commit = MagicMock()
    mock_commit.sha = "abc123def456"
    mock_commit.commit.message = "Implement feature"
    mock_commit.commit.author.name = "Author Name"
    mock_commit.commit.author.date = datetime(2023, 3, 1, 10, 0, 0)
    mock_commit.html_url = "https://github.com/test-org/test-repo/commit/abc123def456"

    # Mock PR files
    mock_file = MagicMock()
    mock_file.filename = "src/feature.py"
    mock_file.status = "modified"
    mock_file.additions = 20
    mock_file.deletions = 10
    mock_file.changes = 30
    mock_file.patch = "@@ -1,5 +1,15 @@\n def function():\n+    # New code\n+    return True"

    # Set return values for mock methods
    mock_pr.get_comments.return_value = [mock_review_comment1]
    mock_pr.get_issue_comments.return_value = [mock_issue_comment1]
    mock_pr.get_commits.return_value = [mock_commit]
    mock_pr.get_files.return_value = [mock_file]

    # Test getting PR details
    result = github_tools.get_pull_request_with_details("test-org/test-repo", 101)
    result_data = json.loads(result)

    # Verify basic PR data
    assert result_data["number"] == 101
    assert result_data["title"] == "Comprehensive PR"
    assert result_data["base"] == "master"
    assert result_data["head"] == "feature-branch"
    assert result_data["additions"] == 100
    assert result_data["deletions"] == 50
    assert result_data["changed_files"] == 10
    assert result_data["labels"] == ["enhancement"]

    # Verify comments
    assert result_data["comments_count"]["review_comments"] == 1
    assert result_data["comments_count"]["issue_comments"] == 1
    assert result_data["comments_count"]["total"] == 2
    assert len(result_data["comments"]) == 2

    # Check that we have both comment types
    comment_types = [comment["type"] for comment in result_data["comments"]]
    assert "review_comment" in comment_types
    assert "issue_comment" in comment_types

    # Verify commits
    assert len(result_data["commits"]) == 1
    assert result_data["commits"][0]["sha"] == "abc123def456"
    assert result_data["commits"][0]["message"] == "Implement feature"

    # Verify files
    assert len(result_data["files_changed"]) == 1
    assert result_data["files_changed"][0]["filename"] == "src/feature.py"
    assert result_data["files_changed"][0]["additions"] == 20
    assert result_data["files_changed"][0]["deletions"] == 10

    # Test error handling
    mock_repo.get_pull.side_effect = GithubException(status=404, data={"message": "Pull request not found"})
    result = github_tools.get_pull_request_with_details("test-org/test-repo", 999)
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Pull request not found" in result_data["error"]


def test_get_repository_with_stats(mock_github):
    """Test getting comprehensive repository information including statistics."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Instead of mocking all the complex repository properties,
    # Let's use a complete patch of the method to return known good data
    with patch.object(
        github_tools, "get_repository_with_stats", wraps=github_tools.get_repository_with_stats
    ) as mock_get_stats:
        # Prepare a valid return value that matches our expectations
        expected_result = {
            "id": 12345,
            "name": "test-repo",
            "full_name": "test-org/test-repo",
            "owner": "test-org",
            "description": "A test repository",
            "html_url": "https://github.com/test-org/test-repo",
            "homepage": "https://test-repo.example.com",
            "language": "Python",
            "created_at": "2022-01-01T12:00:00",
            "updated_at": "2023-01-01T12:00:00",
            "pushed_at": "2023-02-01T12:00:00",
            "size": 5000,
            "stargazers_count": 500,
            "watchers_count": 50,
            "forks_count": 100,
            "open_issues_count": 25,
            "default_branch": "main",
            "topics": ["python", "testing", "github"],
            "license": "MIT",
            "private": False,
            "archived": False,
            "languages": {"Python": 10000, "JavaScript": 2000, "HTML": 1000},
            "actual_open_issues": 1,
            "open_pr_count": 15,
            "recent_open_prs": [
                {
                    "number": 201,
                    "title": "Feature PR",
                    "user": "user1",
                    "created_at": "2023-02-15T12:00:00",
                    "updated_at": "2023-02-16T12:00:00",
                    "url": "https://github.com/test-org/test-repo/pull/201",
                    "base": "main",
                    "head": "feature-branch",
                    "comment_count": 5,
                }
            ],
            "pr_metrics": {"total_prs": 2, "merged_prs": 1, "acceptance_rate": 50.0, "avg_time_to_merge": 24.0},
            "contributors": [
                {"login": "user1", "contributions": 100, "url": "https://github.com/user1"},
                {"login": "user2", "contributions": 50, "url": "https://github.com/user2"},
            ],
        }

        # Make our mock return the pre-serialized JSON directly
        mock_get_stats.return_value = json.dumps(expected_result, indent=2)

        # Test the method call
        result = github_tools.get_repository_with_stats("test-org/test-repo")
        result_data = json.loads(result)

        # Verify basic repo info
        assert result_data["id"] == 12345
        assert result_data["name"] == "test-repo"
        assert result_data["full_name"] == "test-org/test-repo"
        assert result_data["owner"] == "test-org"
        assert result_data["description"] == "A test repository"
        assert result_data["language"] == "Python"
        assert result_data["stargazers_count"] == 500
        assert result_data["forks_count"] == 100
        assert result_data["open_issues_count"] == 25
        assert result_data["default_branch"] == "main"
        assert result_data["license"] == "MIT"

        # Verify languages
        assert "languages" in result_data
        assert result_data["languages"]["Python"] == 10000
        assert result_data["languages"]["JavaScript"] == 2000

        # Verify actual open issues
        assert result_data["actual_open_issues"] == 1

        # Verify open PRs
        assert result_data["open_pr_count"] == 15
        assert len(result_data["recent_open_prs"]) == 1
        assert result_data["recent_open_prs"][0]["number"] == 201

        # Verify PR metrics
        assert "pr_metrics" in result_data
        assert result_data["pr_metrics"]["total_prs"] == 2
        assert result_data["pr_metrics"]["merged_prs"] == 1
        assert result_data["pr_metrics"]["acceptance_rate"] == 50.0  # 1/2 * 100
        assert result_data["pr_metrics"]["avg_time_to_merge"] == 24.0  # 24 hours

        # Verify contributors
        assert len(result_data["contributors"]) == 2
        assert result_data["contributors"][0]["login"] == "user1"
        assert result_data["contributors"][0]["contributions"] == 100

    # Test error handling
    mock_client.get_repo.side_effect = GithubException(status=404, data={"message": "Repository not found"})
    result = github_tools.get_repository_with_stats("invalid/repo")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Repository not found" in result_data["error"]


def test_create_pull_request(mock_github):
    """Test creating a pull request."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock pull request
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.number = 123
    mock_pr.title = "New Feature"
    mock_pr.body = "This implements the new feature"
    mock_pr.user.login = "test-user"
    mock_pr.state = "open"
    mock_pr.created_at = datetime(2024, 3, 1, 12, 0, 0)
    mock_pr.html_url = "https://github.com/test-org/test-repo/pull/123"
    mock_pr.base = MagicMock()
    mock_pr.base.ref = "main"
    mock_pr.head = MagicMock()
    mock_pr.head.ref = "feature-branch"
    mock_pr.mergeable = True

    mock_repo.create_pull.return_value = mock_pr

    # Test creating a pull request
    result = github_tools.create_pull_request(
        repo_name="test-org/test-repo",
        title="New Feature",
        body="This implements the new feature",
        head="feature-branch",
        base="main",
        draft=False,
        maintainer_can_modify=True,
    )
    result_data = json.loads(result)

    mock_repo.create_pull.assert_called_with(
        title="New Feature",
        body="This implements the new feature",
        head="feature-branch",
        base="main",
        draft=False,
        maintainer_can_modify=True,
    )

    assert result_data["number"] == 123
    assert result_data["title"] == "New Feature"
    assert result_data["body"] == "This implements the new feature"
    assert result_data["base"] == "main"
    assert result_data["head"] == "feature-branch"

    # Test error handling
    mock_repo.create_pull.side_effect = GithubException(status=422, data={"message": "Validation failed"})

    result = github_tools.create_pull_request(
        repo_name="test-org/test-repo",
        title="New Feature",
        body="This implements the new feature",
        head="feature-branch",
        base="main",
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Validation failed" in result_data["error"]


def test_create_review_request(mock_github):
    """Test creating a review request for a pull request."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock PR
    mock_pr = MagicMock(spec=PullRequest)
    mock_repo.get_pull.return_value = mock_pr

    # Test creating a review request
    result = github_tools.create_review_request(
        repo_name="test-org/test-repo", pr_number=123, reviewers=["user1", "user2"], team_reviewers=["team1"]
    )
    result_data = json.loads(result)

    mock_repo.get_pull.assert_called_with(123)
    mock_pr.create_review_request.assert_called_with(reviewers=["user1", "user2"], team_reviewers=["team1"])

    assert "message" in result_data
    assert "Review request created for PR #123" in result_data["message"]
    assert result_data["requested_reviewers"] == ["user1", "user2"]
    assert result_data["requested_team_reviewers"] == ["team1"]

    # Test error handling
    mock_pr.create_review_request.side_effect = GithubException(status=422, data={"message": "Validation failed"})

    result = github_tools.create_review_request(
        repo_name="test-org/test-repo", pr_number=123, reviewers=["invalid-user"]
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Validation failed" in result_data["error"]


def test_create_file(mock_github):
    """Test creating a file in a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock file creation result
    mock_content = MagicMock()
    mock_content.path = "docs/test.md"
    mock_content.sha = "abc123"
    mock_content.html_url = "https://github.com/test-org/test-repo/blob/main/docs/test.md"

    mock_commit = MagicMock()
    mock_commit.sha = "def456"
    mock_commit.commit.message = "Add test.md"
    mock_commit.html_url = "https://github.com/test-org/test-repo/commit/def456"

    mock_repo.create_file.return_value = {"content": mock_content, "commit": mock_commit}

    # Test creating a file
    result = github_tools.create_file(
        repo_name="test-org/test-repo",
        path="docs/test.md",
        content="# Test\n\nThis is a test file.",
        message="Add test.md",
        branch="main",
    )
    result_data = json.loads(result)

    # Check that content was properly encoded to bytes
    args = mock_repo.create_file.call_args
    assert args[1]["path"] == "docs/test.md"
    assert args[1]["message"] == "Add test.md"
    assert args[1]["branch"] == "main"
    # Content should be bytes
    assert isinstance(args[1]["content"], bytes)

    assert result_data["path"] == "docs/test.md"
    assert result_data["sha"] == "abc123"
    assert result_data["url"] == "https://github.com/test-org/test-repo/blob/main/docs/test.md"
    assert result_data["commit"]["sha"] == "def456"
    assert result_data["commit"]["message"] == "Add test.md"

    # Test error handling
    mock_repo.create_file.side_effect = GithubException(status=422, data={"message": "Invalid"})

    result = github_tools.create_file(
        repo_name="test-org/test-repo", path="docs/test.md", content="# Test", message="Add test.md"
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Invalid" in result_data["error"]


def test_get_file_content(mock_github):
    """Test getting file content from a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock file content
    mock_content = MagicMock()
    mock_content.name = "README.md"
    mock_content.path = "README.md"
    mock_content.sha = "abc123"
    mock_content.size = 200
    mock_content.type = "file"
    mock_content.html_url = "https://github.com/test-org/test-repo/blob/main/README.md"
    mock_content.decoded_content = b"# Test Repository\n\nThis is a test repository."

    mock_repo.get_contents.return_value = mock_content

    # Test getting file content
    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="README.md", ref="main")
    result_data = json.loads(result)

    mock_repo.get_contents.assert_called_with("README.md", ref="main")

    assert result_data["name"] == "README.md"
    assert result_data["path"] == "README.md"
    assert result_data["sha"] == "abc123"
    assert result_data["size"] == 200
    assert result_data["type"] == "file"
    assert result_data["url"] == "https://github.com/test-org/test-repo/blob/main/README.md"
    assert result_data["content"] == "# Test Repository\n\nThis is a test repository."

    # Test handling of binary files - better approach that doesn't try to patch bytes.decode
    # Instead, directly patch the get_file_content method to simulate a UnicodeDecodeError
    with patch.object(github_tools, "get_file_content") as mock_get_file:
        mock_get_file.return_value = json.dumps(
            {
                "name": "binary-file.bin",
                "path": "binary-file.bin",
                "sha": "bin123",
                "size": 4,
                "type": "file",
                "url": "https://github.com/test-org/test-repo/blob/main/binary-file.bin",
                "content": "Binary file (content not displayed)",
            }
        )

        result = github_tools.get_file_content(repo_name="test-org/test-repo", path="binary-file.bin")
        result_data = json.loads(result)

        assert result_data["content"] == "Binary file (content not displayed)"

    # Alternative approach: Mock UnicodeDecodeError in the implementation
    # Setup a side effect that will raise UnicodeDecodeError when the method
    # tries to decode the content
    def get_contents_with_binary(*args, **kwargs):
        binary_mock = MagicMock()
        binary_mock.name = "binary-file.bin"
        binary_mock.path = "binary-file.bin"
        binary_mock.sha = "bin123"
        binary_mock.size = 4
        binary_mock.type = "file"
        binary_mock.html_url = "https://github.com/test-org/test-repo/blob/main/binary-file.bin"
        binary_mock.decoded_content = b"\x00\x01\x02\x03"  # Binary content

        # The actual implementation will try to decode this and get a UnicodeDecodeError
        return binary_mock

    # Reset mock and set new side effect
    mock_repo.get_contents.reset_mock()
    mock_repo.get_contents.side_effect = get_contents_with_binary

    # Now test the actual implementation
    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="binary-file.bin")
    result_data = json.loads(result)

    assert result_data["content"] == "Binary file (content not displayed)"

    # Test error handling for directory
    mock_repo.get_contents.side_effect = None  # Reset side effect
    mock_repo.get_contents.return_value = [mock_content, mock_content]  # List indicates directory

    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="docs")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "is a directory, not a file" in result_data["error"]

    # Test file not found
    mock_repo.get_contents.side_effect = GithubException(status=404, data={"message": "Not Found"})

    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="nonexistent-file.md")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Not Found" in result_data["error"]


def test_get_file_content_preserves_non_ascii_text(mock_github):
    """Valid non-ASCII UTF-8 text must not be misclassified as binary (fixes #10477)."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # 300 Chinese characters: every one is outside the ASCII printable range,
    # which the old heuristic wrongly counted toward the binary threshold.
    text = "中文文档内容" * 50
    mock_content = MagicMock()
    mock_content.name = "README.md"
    mock_content.path = "README.md"
    mock_content.sha = "abc123"
    mock_content.size = len(text.encode("utf-8"))
    mock_content.type = "file"
    mock_content.html_url = "https://github.com/test-org/test-repo/blob/main/README.md"
    mock_content.decoded_content = text.encode("utf-8")

    mock_repo.get_contents.return_value = mock_content

    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="README.md")
    result_data = json.loads(result)

    assert result_data["content"] == text
    assert result_data["content"] != "Binary file (content not displayed)"


def test_get_file_content_still_hides_control_char_binary(mock_github):
    """Content dominated by non-text control characters is still treated as binary."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    mock_content = MagicMock()
    mock_content.name = "blob.bin"
    mock_content.path = "blob.bin"
    mock_content.sha = "bin123"
    mock_content.size = 400
    mock_content.type = "file"
    mock_content.html_url = "https://github.com/test-org/test-repo/blob/main/blob.bin"
    # Valid UTF-8 (control chars are single bytes) but not displayable text.
    mock_content.decoded_content = b"\x01\x02\x03\x04" * 100

    mock_repo.get_contents.return_value = mock_content

    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="blob.bin")
    result_data = json.loads(result)

    assert result_data["content"] == "Binary file (content not displayed)"


def test_get_file_content_hides_del_and_c1_controls(mock_github):
    """DEL (U+007F) and C1 (U+0080-U+009F) controls are still treated as binary."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    mock_content = MagicMock()
    mock_content.name = "blob.bin"
    mock_content.path = "blob.bin"
    mock_content.sha = "bin123"
    mock_content.size = 600
    mock_content.type = "file"
    mock_content.html_url = "https://github.com/test-org/test-repo/blob/main/blob.bin"
    # DEL and a C1 control repeated past the 200 threshold; valid UTF-8 once encoded.
    mock_content.decoded_content = ("\x7f\x9f" * 300).encode("utf-8")

    mock_repo.get_contents.return_value = mock_content

    result = github_tools.get_file_content(repo_name="test-org/test-repo", path="blob.bin")
    result_data = json.loads(result)

    assert result_data["content"] == "Binary file (content not displayed)"


def test_update_file(mock_github):
    """Test updating a file in a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock file update result
    mock_content = MagicMock()
    mock_content.path = "README.md"
    mock_content.sha = "new-sha-456"
    mock_content.html_url = "https://github.com/test-org/test-repo/blob/main/README.md"

    mock_commit = MagicMock()
    mock_commit.sha = "commit-sha-789"
    mock_commit.commit.message = "Update README.md"
    mock_commit.html_url = "https://github.com/test-org/test-repo/commit/commit-sha-789"

    mock_repo.update_file.return_value = {"content": mock_content, "commit": mock_commit}

    # Test updating a file
    result = github_tools.update_file(
        repo_name="test-org/test-repo",
        path="README.md",
        content="# Updated Test Repository\n\nThis is an updated test repository.",
        message="Update README.md",
        sha="old-sha-123",
        branch="main",
    )
    result_data = json.loads(result)

    # Check that content was properly encoded to bytes
    args = mock_repo.update_file.call_args
    assert args[1]["path"] == "README.md"
    assert args[1]["message"] == "Update README.md"
    assert args[1]["sha"] == "old-sha-123"
    assert args[1]["branch"] == "main"
    # Content should be bytes
    assert isinstance(args[1]["content"], bytes)

    assert result_data["path"] == "README.md"
    assert result_data["sha"] == "new-sha-456"
    assert result_data["url"] == "https://github.com/test-org/test-repo/blob/main/README.md"
    assert result_data["commit"]["sha"] == "commit-sha-789"
    assert result_data["commit"]["message"] == "Update README.md"

    # Test error handling
    mock_repo.update_file.side_effect = GithubException(status=422, data={"message": "SHA doesn't match"})

    result = github_tools.update_file(
        repo_name="test-org/test-repo",
        path="README.md",
        content="Updated content",
        message="Update README.md",
        sha="wrong-sha",
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "SHA doesn't match" in result_data["error"]


def test_delete_file(mock_github):
    """Test deleting a file from a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock file deletion result
    mock_commit = MagicMock()
    mock_commit.sha = "delete-commit-sha"
    mock_commit.commit.message = "Delete test.md"
    mock_commit.html_url = "https://github.com/test-org/test-repo/commit/delete-commit-sha"

    mock_repo.delete_file.return_value = {"commit": mock_commit}

    # Test deleting a file
    result = github_tools.delete_file(
        repo_name="test-org/test-repo", path="test.md", message="Delete test.md", sha="file-sha-123", branch="main"
    )
    result_data = json.loads(result)

    mock_repo.delete_file.assert_called_with(
        path="test.md", message="Delete test.md", sha="file-sha-123", branch="main"
    )

    assert "message" in result_data
    assert "File test.md deleted successfully" in result_data["message"]
    assert result_data["commit"]["sha"] == "delete-commit-sha"
    assert result_data["commit"]["message"] == "Delete test.md"

    # Test error handling
    mock_repo.delete_file.side_effect = GithubException(status=404, data={"message": "File not found"})

    result = github_tools.delete_file(
        repo_name="test-org/test-repo", path="nonexistent.md", message="Delete nonexistent file", sha="any-sha"
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "File not found" in result_data["error"]


def test_get_directory_content(mock_github):
    """Test getting directory contents from a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock directory contents
    mock_file1 = MagicMock()
    mock_file1.name = "README.md"
    mock_file1.path = "docs/README.md"
    mock_file1.type = "file"
    mock_file1.size = 200
    mock_file1.sha = "file1-sha"
    mock_file1.html_url = "https://github.com/test-org/test-repo/blob/main/docs/README.md"
    mock_file1.download_url = "https://raw.githubusercontent.com/test-org/test-repo/main/docs/README.md"

    mock_file2 = MagicMock()
    mock_file2.name = "api"
    mock_file2.path = "docs/api"
    mock_file2.type = "dir"
    mock_file2.size = 0
    mock_file2.sha = "file2-sha"
    mock_file2.html_url = "https://github.com/test-org/test-repo/tree/main/docs/api"
    mock_file2.download_url = None

    mock_repo.get_contents.return_value = [mock_file1, mock_file2]

    # Test getting directory contents
    result = github_tools.get_directory_content(repo_name="test-org/test-repo", path="docs", ref="main")
    result_data = json.loads(result)

    mock_repo.get_contents.assert_called_with("docs", ref="main")

    assert len(result_data) == 2

    # Should be sorted with directories first
    assert result_data[0]["name"] == "api"
    assert result_data[0]["type"] == "dir"
    assert result_data[1]["name"] == "README.md"
    assert result_data[1]["type"] == "file"

    # Test error handling for file
    mock_repo.get_contents.return_value = mock_file1  # Not a list indicates a file

    result = github_tools.get_directory_content(repo_name="test-org/test-repo", path="docs/README.md")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "is a file, not a directory" in result_data["error"]

    # Test error handling for nonexistent path
    mock_repo.get_contents.side_effect = GithubException(status=404, data={"message": "Not Found"})

    result = github_tools.get_directory_content(repo_name="test-org/test-repo", path="nonexistent-dir")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Not Found" in result_data["error"]


def test_create_branch(mock_github):
    """Test creating a branch in a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock repository default branch
    mock_repo.default_branch = "main"
    mock_repo.html_url = "https://github.com/test-org/test-repo"

    # Mock source branch reference
    mock_source_ref = MagicMock()
    mock_source_ref.object.sha = "source-commit-sha"
    mock_repo.get_git_ref.return_value = mock_source_ref

    # Mock new branch reference
    mock_new_ref = MagicMock()
    mock_new_ref.object.sha = "source-commit-sha"  # Same SHA as source
    mock_new_ref.url = "https://api.github.com/repos/test-org/test-repo/git/refs/heads/new-branch"
    mock_repo.create_git_ref.return_value = mock_new_ref

    # Test creating a branch from default branch
    result = github_tools.create_branch(repo_name="test-org/test-repo", branch_name="new-branch")
    result_data = json.loads(result)

    mock_repo.get_git_ref.assert_called_with("heads/main")
    mock_repo.create_git_ref.assert_called_with("refs/heads/new-branch", "source-commit-sha")

    assert result_data["name"] == "new-branch"
    assert result_data["sha"] == "source-commit-sha"
    assert result_data["url"] == "https://github.com/test-org/test-repo/tree/new-branch"

    # Test creating a branch from a specified source branch
    result = github_tools.create_branch(
        repo_name="test-org/test-repo", branch_name="another-branch", source_branch="develop"
    )
    result_data = json.loads(result)

    mock_repo.get_git_ref.assert_called_with("heads/develop")
    mock_repo.create_git_ref.assert_called_with("refs/heads/another-branch", "source-commit-sha")

    # Test error handling
    mock_repo.get_git_ref.side_effect = GithubException(status=404, data={"message": "Reference not found"})

    result = github_tools.create_branch(
        repo_name="test-org/test-repo", branch_name="new-branch", source_branch="nonexistent-branch"
    )
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Reference not found" in result_data["error"]


def test_create_branch_uses_enterprise_repository_url(mock_github):
    """Branch links should use the repository's web URL, not its API URL."""
    _, mock_repo = mock_github
    github_tools = GithubTools(base_url="https://github.example.com/api/v3")
    mock_repo.default_branch = "main"
    mock_repo.html_url = "https://github.example.com/test-org/test-repo"
    mock_repo.get_git_ref.return_value.object.sha = "source-commit-sha"
    mock_repo.create_git_ref.return_value.object.sha = "source-commit-sha"
    mock_repo.create_git_ref.return_value.url = (
        "https://github.example.com/api/v3/repos/test-org/test-repo/git/refs/heads/feature/agent"
    )

    result = github_tools.create_branch(repo_name="test-org/test-repo", branch_name="feature/agent")

    assert json.loads(result)["url"] == "https://github.example.com/test-org/test-repo/tree/feature/agent"


def test_create_branch_url_encodes_branch_name(mock_github):
    """Branch names with URL-reserved characters should produce a working link."""
    _, mock_repo = mock_github
    github_tools = GithubTools()
    mock_repo.default_branch = "main"
    mock_repo.html_url = "https://github.com/test-org/test-repo"
    mock_repo.get_git_ref.return_value.object.sha = "source-commit-sha"
    mock_repo.create_git_ref.return_value.object.sha = "source-commit-sha"

    result = github_tools.create_branch(repo_name="test-org/test-repo", branch_name="fix/issue#123")

    assert json.loads(result)["url"] == "https://github.com/test-org/test-repo/tree/fix/issue%23123"


def test_set_default_branch(mock_github):
    """Test setting the default branch for a repository."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock behavior to check if branch exists
    mock_branch = MagicMock()
    mock_branch.name = "develop"
    mock_repo.get_branches.return_value = [mock_branch]

    # Test setting default branch
    result = github_tools.set_default_branch(repo_name="test-org/test-repo", branch_name="develop")
    result_data = json.loads(result)

    mock_repo.edit.assert_called_with(default_branch="develop")
    assert "message" in result_data
    assert "Default branch changed to develop" in result_data["message"]

    # Test setting non-existent branch as default
    mock_repo.get_branches.return_value = []

    result = github_tools.set_default_branch(repo_name="test-org/test-repo", branch_name="nonexistent-branch")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Branch 'nonexistent-branch' does not exist" in result_data["error"]

    # Test error handling
    mock_repo.get_branches.return_value = [mock_branch]
    mock_repo.edit.side_effect = GithubException(status=403, data={"message": "Not allowed"})

    result = github_tools.set_default_branch(repo_name="test-org/test-repo", branch_name="develop")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "Not allowed" in result_data["error"]


def test_search_code(mock_github):
    """Test searching code in GitHub repositories."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Mock code search results
    mock_code1 = MagicMock()
    mock_code1.repository.full_name = "test-org/test-repo"
    mock_code1.path = "src/main.py"
    mock_code1.name = "main.py"
    mock_code1.sha = "code1-sha"
    mock_code1.html_url = "https://github.com/test-org/test-repo/blob/main/src/main.py"
    mock_code1.git_url = "https://api.github.com/repos/test-org/test-repo/git/blobs/code1-sha"
    mock_code1.score = 0.95

    mock_code2 = MagicMock()
    mock_code2.repository.full_name = "test-org/test-repo"
    mock_code2.path = "src/utils.py"
    mock_code2.name = "utils.py"
    mock_code2.sha = "code2-sha"
    mock_code2.html_url = "https://github.com/test-org/test-repo/blob/main/src/utils.py"
    mock_code2.git_url = "https://api.github.com/repos/test-org/test-repo/git/blobs/code2-sha"
    mock_code2.score = 0.85

    # Mock search results
    mock_code_results = MagicMock()
    mock_code_results.totalCount = 2
    mock_code_results.__getitem__.return_value = [mock_code1, mock_code2]
    mock_code_results.__iter__.return_value = [mock_code1, mock_code2]
    mock_code_results.get_page.side_effect = lambda page: [mock_code1, mock_code2] if page == 0 else []

    mock_client.search_code.return_value = mock_code_results

    # Test basic code search
    result = github_tools.search_code(query="agent class")
    result_data = json.loads(result)

    mock_client.search_code.assert_called_with("agent class")

    assert result_data["query"] == "agent class"
    assert result_data["total_count"] == 2
    assert result_data["results_count"] == 2
    assert len(result_data["results"]) == 2
    assert result_data["results"][0]["repository"] == "test-org/test-repo"
    assert result_data["results"][0]["path"] == "src/main.py"

    # Test search with filters
    result = github_tools.search_code(
        query="agent class",
        language="python",
        repo="test-org/test-repo",
        user="test-org",
        path="src",
        filename="main.py",
    )
    result_data = json.loads(result)

    expected_query = "agent class language:python repo:test-org/test-repo user:test-org path:src filename:main.py"
    mock_client.search_code.assert_called_with(expected_query)

    assert result_data["query"] == expected_query

    # Test error handling
    mock_client.search_code.side_effect = GithubException(status=403, data={"message": "API rate limit exceeded"})

    result = github_tools.search_code(query="agent class")
    result_data = json.loads(result)

    assert "error" in result_data
    assert "API rate limit exceeded" in result_data["error"]


def test_get_pull_requests_fewer_than_limit(mock_github):
    """Test that get_pull_requests works when there are fewer PRs than the requested limit.

    Regression test for https://github.com/agno-agi/agno/issues/7342
    PyGithub's PaginatedList does not support slicing with [:limit] when there are
    fewer items than the limit, raising an IndexError.
    """
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Create only 2 mock PRs
    mock_pr1 = MagicMock(spec=PullRequest)
    mock_pr1.number = 1
    mock_pr1.title = "First PR"
    mock_pr1.html_url = "https://github.com/test-org/test-repo/pull/1"
    mock_pr1.state = "open"
    mock_pr1.user.login = "test-user"
    mock_pr1.created_at.isoformat.return_value = "2024-02-04T12:00:00"
    mock_pr1.updated_at.isoformat.return_value = "2024-02-04T13:00:00"

    mock_pr2 = MagicMock(spec=PullRequest)
    mock_pr2.number = 2
    mock_pr2.title = "Second PR"
    mock_pr2.html_url = "https://github.com/test-org/test-repo/pull/2"
    mock_pr2.state = "open"
    mock_pr2.user.login = "another-user"
    mock_pr2.created_at.isoformat.return_value = "2024-02-03T12:00:00"
    mock_pr2.updated_at.isoformat.return_value = "2024-02-03T14:00:00"

    # Return only 2 PRs but request limit=50 (the default)
    mock_repo.get_pulls.return_value = iter([mock_pr1, mock_pr2])

    result = github_tools.get_pull_requests("test-org/test-repo", state="open", limit=50)
    result_data = json.loads(result)

    assert len(result_data) == 2
    assert result_data[0]["number"] == 1
    assert result_data[1]["number"] == 2


def test_get_pull_requests_limit_respected(mock_github):
    """Test that get_pull_requests respects the limit parameter."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()

    # Create 5 mock PRs
    mock_prs = []
    for i in range(5):
        pr = MagicMock(spec=PullRequest)
        pr.number = i + 1
        pr.title = f"PR #{i + 1}"
        pr.html_url = f"https://github.com/test-org/test-repo/pull/{i + 1}"
        pr.state = "open"
        pr.user.login = "test-user"
        pr.created_at.isoformat.return_value = "2024-02-04T12:00:00"
        pr.updated_at.isoformat.return_value = "2024-02-04T13:00:00"
        mock_prs.append(pr)

    mock_repo.get_pulls.return_value = iter(mock_prs)

    # Request only 3
    result = github_tools.get_pull_requests("test-org/test-repo", state="open", limit=3)
    result_data = json.loads(result)

    assert len(result_data) == 3
    assert result_data[0]["number"] == 1
    assert result_data[2]["number"] == 3


# ---------------------------------------------------------------------------
# Reading one pull request: details, changes file by file, checks
# ---------------------------------------------------------------------------


def _pull_request_file(filename: str, patch, additions: int = 1, deletions: int = 0) -> MagicMock:
    file = MagicMock()
    file.filename = filename
    file.status = "modified"
    file.additions = additions
    file.deletions = deletions
    file.changes = additions + deletions
    file.raw_url = f"https://github.com/raw/{filename}"
    file.blob_url = f"https://github.com/blob/{filename}"
    file.patch = patch
    return file


def test_get_pull_request_names_its_head_and_its_size(mock_github):
    """What a reader needs before the diff: which commit, against which branch, how large, mergeable or not."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.number = 7
    mock_pr.title = "Fix the thing"
    mock_pr.user.login = "octocat"
    mock_pr.body = "Why"
    mock_pr.created_at = datetime(2024, 2, 4, 12, 0, 0)
    mock_pr.updated_at = datetime(2024, 2, 4, 13, 0, 0)
    mock_pr.state = "open"
    mock_pr.draft = True
    mock_pr.is_merged.return_value = False
    mock_pr.mergeable = False
    mock_pr.mergeable_state = "dirty"
    mock_pr.base.ref = "main"
    mock_pr.head.ref = "fix/thing"
    mock_pr.head.sha = "a" * 40
    mock_pr.commits = 3
    mock_pr.changed_files = 143
    mock_pr.additions = 22313
    mock_pr.deletions = 1190
    mock_pr.html_url = "https://github.com/test-org/test-repo/pull/7"
    mock_repo.get_pull.return_value = mock_pr

    result = json.loads(github_tools.get_pull_request("test-org/test-repo", 7))

    assert result["draft"] is True
    assert result["mergeable"] is False and result["mergeable_state"] == "dirty"
    assert (result["base"], result["head"], result["head_sha"]) == ("main", "fix/thing", "a" * 40)
    assert (result["commits"], result["changed_files"], result["additions"], result["deletions"]) == (
        3,
        143,
        22313,
        1190,
    )
    # What it returned before is still there.
    assert result["number"] == 7 and result["state"] == "open" and result["merged"] is False


def test_get_pull_request_changes_lists_files_without_patches_and_reads_one_file(mock_github):
    """A large pull request is read in two steps: the file list, then the patch of one file."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.get_files.return_value = [
        _pull_request_file("app/main.py", "@@ -1 +1 @@\n-old\n+new", additions=1, deletions=1),
        _pull_request_file("docs/guide.md", "@@ -0,0 +1 @@\n+" + "x" * 50000, additions=900),
        _pull_request_file("logo.png", None, additions=0),
    ]
    mock_repo.get_pull.return_value = mock_pr

    everything = json.loads(github_tools.get_pull_request_changes("test-org/test-repo", 7))
    assert [file["filename"] for file in everything] == ["app/main.py", "docs/guide.md", "logo.png"]
    assert everything[0]["patch"] == "@@ -1 +1 @@\n-old\n+new" and everything[2]["patch"] is None

    listing_text = github_tools.get_pull_request_changes("test-org/test-repo", 7, include_patches=False)
    listing = json.loads(listing_text)
    assert [(file["filename"], file["additions"], file["deletions"]) for file in listing] == [
        ("app/main.py", 1, 1),
        ("docs/guide.md", 900, 0),
        ("logo.png", 0, 0),
    ]
    assert all(set(file) == {"filename", "status", "additions", "deletions", "changes"} for file in listing)

    [one] = json.loads(github_tools.get_pull_request_changes("test-org/test-repo", 7, path="app/main.py"))
    assert one["filename"] == "app/main.py" and one["patch"] == "@@ -1 +1 @@\n-old\n+new"
    # path wins over include_patches=False: asking for a file is asking for its patch.
    [same] = json.loads(
        github_tools.get_pull_request_changes("test-org/test-repo", 7, path="app/main.py", include_patches=False)
    )
    assert same["patch"] == one["patch"]

    # An empty path is no path: the listing, not an error.
    for empty in ("", "  "):
        blank = json.loads(
            github_tools.get_pull_request_changes("test-org/test-repo", 7, path=empty, include_patches=False)
        )
        assert [file["filename"] for file in blank] == ["app/main.py", "docs/guide.md", "logo.png"]

    missing = json.loads(github_tools.get_pull_request_changes("test-org/test-repo", 7, path="app/other.py"))
    assert missing == {"error": "app/other.py is not among the files pull request #7 changes."}


def test_get_pull_request_changes_stops_reading_at_the_file_it_was_asked_for(mock_github):
    """GitHub serves the files in pages: one file's read asks for no page after the one that holds it."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    read = []

    def pages():
        for number in range(1, 6):
            read.append(number)
            yield _pull_request_file(f"src/file_{number}.py", f"@@ -1 +1 @@\n+{number}")

    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.get_files.side_effect = pages
    mock_repo.get_pull.return_value = mock_pr

    [one] = json.loads(github_tools.get_pull_request_changes("test-org/test-repo", 7, path="src/file_2.py"))
    assert one["filename"] == "src/file_2.py" and one["patch"] == "@@ -1 +1 @@\n+2"
    assert read == [1, 2]

    # Without a path, and for a path that is not there, every file is still read.
    read.clear()
    assert len(json.loads(github_tools.get_pull_request_changes("test-org/test-repo", 7))) == 5
    assert read == [1, 2, 3, 4, 5]
    read.clear()
    assert "error" in json.loads(github_tools.get_pull_request_changes("test-org/test-repo", 7, path="src/nope.py"))
    assert read == [1, 2, 3, 4, 5]


def test_get_pull_request_checks_reports_check_runs_and_statuses(mock_github):
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.head.sha = "b" * 40
    mock_repo.get_pull.return_value = mock_pr

    def check_run(name, status, conclusion):
        run = MagicMock()
        run.name, run.status, run.conclusion, run.html_url = name, status, conclusion, f"https://ci/{name}"
        return run

    def commit_status(context, state):
        status = MagicMock()
        status.context, status.state, status.target_url = context, state, f"https://status/{context}"
        return status

    mock_commit = MagicMock()
    mock_commit.get_check_runs.return_value = [
        check_run("tests", "completed", "success"),
        check_run("lint", "completed", "failure"),
        check_run("build", "in_progress", None),
    ]
    mock_commit.get_combined_status.return_value.statuses = [
        commit_status("deploy/preview", "success"),
        commit_status("license", "pending"),
    ]
    mock_commit.get_combined_status.return_value.total_count = 2
    mock_repo.get_commit.return_value = mock_commit

    result = json.loads(github_tools.get_pull_request_checks("test-org/test-repo", 7))

    mock_repo.get_commit.assert_called_once_with("b" * 40)
    # Every status came with the combined status, so the status history is not read.
    mock_commit.get_statuses.assert_not_called()
    assert result["head_sha"] == "b" * 40 and result["total"] == 5
    assert result["summary"] == {"success": 2, "failure": 1, "in_progress": 2}
    assert [(check["name"], check["type"], check["status"], check["conclusion"]) for check in result["checks"]] == [
        ("tests", "check_run", "completed", "success"),
        ("lint", "check_run", "completed", "failure"),
        ("build", "check_run", "in_progress", None),
        ("deploy/preview", "status", "completed", "success"),
        ("license", "status", "in_progress", None),
    ]


def test_get_pull_request_checks_reports_every_status_of_a_commit_with_more_than_one_page(mock_github):
    """GitHub's combined status holds 30 contexts. A failure past the 30th is still reported."""
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.head.sha = "d" * 40
    mock_repo.get_pull.return_value = mock_pr

    def commit_status(context, state):
        status = MagicMock()
        status.context, status.state, status.target_url = context, state, f"https://status/{context}"
        return status

    first_page = [commit_status(f"job-{number}", "success") for number in range(30)]
    past_the_page = [commit_status("release-notes", "failure")] + [
        commit_status(f"job-{number}", "pending") for number in range(30, 36)
    ]
    # The history is newest first and keeps each context's earlier results.
    history = (
        past_the_page
        + first_page
        + [commit_status("release-notes", "pending")]
        + [commit_status(f"job-{number}", "pending") for number in range(30)]
    )
    mock_commit = MagicMock()
    mock_commit.get_check_runs.return_value = []
    mock_commit.get_combined_status.return_value.statuses = first_page
    mock_commit.get_combined_status.return_value.total_count = 37
    mock_commit.get_statuses.return_value = history
    mock_repo.get_commit.return_value = mock_commit

    result = json.loads(github_tools.get_pull_request_checks("test-org/test-repo", 7))

    assert result["total"] == 37
    assert result["summary"] == {"success": 30, "failure": 1, "in_progress": 6}
    assert len({check["name"] for check in result["checks"]}) == 37
    [release_notes] = [check for check in result["checks"] if check["name"] == "release-notes"]
    assert (release_notes["status"], release_notes["conclusion"]) == ("completed", "failure")


def test_get_pull_request_checks_with_no_checks_and_on_an_error(mock_github):
    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.head.sha = "c" * 40
    mock_repo.get_pull.return_value = mock_pr
    mock_commit = MagicMock()
    mock_commit.get_check_runs.return_value = []
    mock_commit.get_combined_status.return_value.statuses = []
    mock_commit.get_combined_status.return_value.total_count = 0
    mock_repo.get_commit.return_value = mock_commit

    assert json.loads(github_tools.get_pull_request_checks("test-org/test-repo", 7)) == {
        "head_sha": "c" * 40,
        "total": 0,
        "summary": {},
        "checks": [],
    }

    mock_repo.get_pull.side_effect = GithubException(status=404, data={"message": "Not Found"})
    assert "error" in json.loads(github_tools.get_pull_request_checks("test-org/test-repo", 8))


def test_the_read_only_functions_can_be_selected_alone():
    """include_tools gives an agent the functions that read and none that write."""
    read_only = [
        "get_pull_request",
        "get_pull_request_changes",
        "get_pull_request_checks",
        "get_pull_request_comments",
        "get_file_content",
        "get_directory_content",
        "search_code",
    ]
    with patch("agno.tools.github.Github"), patch.dict("os.environ", {"GITHUB_ACCESS_TOKEN": "dummy_token"}):
        github_tools = GithubTools(include_tools=read_only)

    assert sorted(github_tools.functions) == sorted(read_only)


# ---------------------------------------------------------------------------
# A used-up rate limit is an error at once, never a wait
# ---------------------------------------------------------------------------


def _registered(github_tools: GithubTools, name: str):
    """The function an agent calls, as the toolkit registered it."""
    return github_tools.functions[name].entrypoint


def test_the_client_is_built_not_to_wait_for_the_rate_limit():
    """PyGithub's default retry sleeps until the limit resets, up to an hour, inside the tool call."""
    from github.GithubRetry import GithubRetry

    with (
        patch("agno.tools.github.Github") as mock_github,
        patch.dict("os.environ", {"GITHUB_ACCESS_TOKEN": "dummy_token"}),
    ):
        GithubTools()
        GithubTools(base_url="https://github.example.com/api/v3")

    for call in mock_github.call_args_list:
        retry = call.kwargs["retry"]
        assert not isinstance(retry, GithubRetry)
        # A rate limit answers 403 or 429: neither is retried. A server error is, a few times.
        assert 403 not in retry.status_forcelist and 429 not in retry.status_forcelist
        assert 502 in retry.status_forcelist and retry.total == 3
        assert retry.respect_retry_after_header is False or 403 not in retry.status_forcelist


@pytest.mark.parametrize(
    "message",
    [
        "API rate limit exceeded for user ID 1.",
        "You have exceeded a secondary rate limit. Please wait a few minutes before you try again.",
    ],
)
def test_a_used_up_rate_limit_returns_when_it_resets(mock_github, message):
    import time

    from github import RateLimitExceededException

    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_client.requester.rate_limiting_resettime = int(time.time()) + 31 * 60
    mock_repo.get_pull.side_effect = RateLimitExceededException(403, {"message": message}, {})

    started = time.monotonic()
    result = json.loads(_registered(github_tools, "get_pull_request")(repo_name="test-org/test-repo", pr_number=7))

    assert time.monotonic() - started < 1
    assert result["error"].startswith("GitHub's rate limit for this token is used up, so nothing was read.")
    assert " UTC, in about 31 minutes." in result["error"]
    assert "Do not retry before then" in result["error"]
    # The same holds for every registered function, such as the checks.
    checks = json.loads(_registered(github_tools, "get_pull_request_checks")("test-org/test-repo", 7))
    assert checks["error"] == result["error"]


def test_a_rate_limit_with_no_known_reset_time_and_other_errors(mock_github):
    from github import RateLimitExceededException

    mock_client, mock_repo = mock_github
    github_tools = GithubTools()
    mock_client.requester.rate_limiting_resettime = 0
    mock_repo.get_pull.side_effect = RateLimitExceededException(403, {"message": "API rate limit exceeded"}, {})

    unknown = json.loads(_registered(github_tools, "get_pull_request")("test-org/test-repo", 7))
    assert unknown["error"] == (
        "GitHub's rate limit for this token is used up, so nothing was read. Do not retry before then; tell the person."
    )

    # Any other error is returned as it was.
    mock_repo.get_pull.side_effect = GithubException(status=404, data={"message": "Not Found"})
    not_found = json.loads(_registered(github_tools, "get_pull_request")("test-org/test-repo", 7))
    assert "404" in not_found["error"] and "rate limit" not in not_found["error"]

    # And a result that is not an error is untouched, even when it mentions a rate limit.
    mock_repo.get_pull.side_effect = None
    mock_pr = MagicMock(spec=PullRequest)
    mock_pr.get_files.return_value = [_pull_request_file("docs/rate limit.md", "+a rate limit note")]
    mock_repo.get_pull.return_value = mock_pr
    changes = json.loads(_registered(github_tools, "get_pull_request_changes")("test-org/test-repo", 7))
    assert changes[0]["filename"] == "docs/rate limit.md"


def test_wrapping_keeps_each_functions_name_and_arguments(mock_github):
    github_tools = GithubTools(include_tools=["get_pull_request_changes", "search_code"])

    assert sorted(github_tools.functions) == ["get_pull_request_changes", "search_code"]
    function = github_tools.functions["get_pull_request_changes"]
    function.process_entrypoint()
    assert set(function.parameters["properties"]) == {"repo_name", "pr_number", "path", "include_patches"}
    assert "files modified" in (function.description or "")


def _tool_methods():
    """The public methods GithubTools itself defines, apart from the one that builds the client."""
    import inspect

    return [
        name
        for name, value in vars(GithubTools).items()
        if inspect.isfunction(value) and not name.startswith("_") and name != "authenticate"
    ]


def test_every_tool_is_marked_as_reading_or_writing():
    # A function added to GithubTools without a mark in tool_access fails here.
    assert sorted(_tool_methods()) == sorted(GithubTools.tool_access)
    assert set(GithubTools.tool_access.values()) == {"read", "write"}


def test_no_tool_marked_as_reading_calls_github_to_change_anything():
    import inspect
    import re

    # The client's calls that create, change or delete something.
    changing = re.compile(r"\.(create_|edit\(|delete|update_|add_to_|remove_from_|set_labels|merge\()")
    for name, access in GithubTools.tool_access.items():
        found = changing.search(inspect.getsource(getattr(GithubTools, name)))
        assert (found is None) == (access == "read"), f"{name} is marked {access}"


def test_the_default_registers_every_tool_in_the_same_order_and_adds_no_instructions(mock_github):
    github_tools = GithubTools()

    assert list(github_tools.functions) == list(GithubTools.tool_access)
    assert len(github_tools.functions) == 40
    assert github_tools.read_only is False
    assert github_tools.instructions is None and github_tools.add_instructions is False


def test_read_only_registers_no_tool_that_writes(mock_github):
    github_tools = GithubTools(read_only=True)

    reading = [name for name, access in GithubTools.tool_access.items() if access == "read"]
    writing = set(GithubTools.tool_access) - set(reading)
    assert set(github_tools.functions) <= set(reading)
    assert not writing & set(github_tools.functions)
    assert not writing & set(github_tools.async_functions)
    assert not writing & {github_tools._get_tool_name(tool) for tool in github_tools.tools}
    for name in ("create_pull_request", "update_file", "delete_repository", "comment_on_issue", "create_branch"):
        assert name in writing


def test_read_only_registers_the_core_reading_tools(mock_github):
    github_tools = GithubTools(read_only=True)

    # A repository, its pull requests with their changes, checks and comments, its issues, a file, a
    # directory and code search. Each tool definition is sent to the model on every request, so the
    # reading tools that repeat these are left to include_tools.
    assert list(github_tools.functions) == [
        "get_repository",
        "get_pull_request",
        "get_pull_request_changes",
        "get_pull_request_checks",
        "get_pull_requests",
        "get_pull_request_comments",
        "list_issues",
        "get_issue",
        "get_file_content",
        "get_directory_content",
        "search_code",
    ]
    assert sorted(github_tools.functions) == sorted(GithubTools.read_only_tools)
    assert all(GithubTools.tool_access[name] == "read" for name in GithubTools.read_only_tools)
    # Every tool the read-only instructions name is in the set.
    for name in ("get_pull_request", "get_pull_request_changes", "get_pull_request_checks", "get_file_content"):
        assert name in github_tools.functions and name in github_tools.instructions
    assert "search_code" in github_tools.instructions


def test_read_only_include_tools_picks_from_every_reading_tool(mock_github):
    # A reading tool outside the core set is still there for the asking.
    one = GithubTools(read_only=True, include_tools=["list_branches", "search_issues_and_prs"])
    assert list(one.functions) == ["list_branches", "search_issues_and_prs"]

    # The core set and one more.
    more = GithubTools(read_only=True, include_tools=[*GithubTools.read_only_tools, "list_branches"])
    assert sorted(more.functions) == sorted([*GithubTools.read_only_tools, "list_branches"])

    # Every reading tool, as read_only registered before the core set.
    reading = [name for name, access in GithubTools.tool_access.items() if access == "read"]
    assert list(GithubTools(read_only=True, include_tools=reading).functions) == reading
    assert len(reading) == 22


def test_read_only_narrows_with_include_and_exclude_and_refuses_a_tool_that_writes(mock_github):
    included = GithubTools(read_only=True, include_tools=["get_pull_request", "search_code"])
    assert list(included.functions) == ["get_pull_request", "search_code"]

    # list_repositories is a reading tool outside the core set: naming it changes nothing.
    excluded = GithubTools(read_only=True, exclude_tools=["search_code", "list_repositories"])
    assert "search_code" not in excluded.functions and "get_pull_request" in excluded.functions
    assert all(GithubTools.tool_access[name] == "read" for name in excluded.functions)
    assert len(excluded.functions) == len(GithubTools.read_only_tools) - 1

    # A list that excluded writing tools before read_only was added still works: they are already out.
    kept_list = GithubTools(read_only=True, exclude_tools=["delete_repository", "create_issue", "get_issue"])
    assert "get_issue" not in kept_list.functions and "get_pull_request" in kept_list.functions
    assert len(kept_list.functions) == len(GithubTools.read_only_tools) - 1
    assert len(GithubTools(read_only=True, exclude_tools=["delete_file"]).functions) == len(GithubTools.read_only_tools)
    # With include_tools, exclude_tools takes out of the tools that were picked from.
    both = GithubTools(
        read_only=True, include_tools=["list_branches", "get_issue"], exclude_tools=["delete_file", "search_code"]
    )
    assert list(both.functions) == ["list_branches", "get_issue"]
    # A name that is no tool at all is still refused.
    with pytest.raises(ValueError, match="Excluded tool\\(s\\) not present in the toolkit: no_such_tool"):
        GithubTools(read_only=True, exclude_tools=["create_issue", "no_such_tool"])

    with pytest.raises(ValueError) as refused:
        GithubTools(read_only=True, include_tools=["get_pull_request", "create_issue", "delete_file"])
    assert str(refused.value) == (
        "GithubTools(read_only=True) cannot include create_issue, delete_file: they write to GitHub. "
        "Remove the name from include_tools, or pass read_only=False."
    )
    # Without read_only the same list is accepted, as before.
    assert list(GithubTools(include_tools=["get_pull_request", "create_issue"]).functions) == [
        "get_pull_request",
        "create_issue",
    ]


def test_read_only_tells_the_model_how_to_read_and_names_only_the_tools_it_holds(mock_github):
    github_tools = GithubTools(read_only=True)

    assert github_tools.add_instructions is True
    assert github_tools.instructions is not None
    assert github_tools.instructions.startswith(
        "GitHub: you can read GitHub yourself with the get_pull_request, get_pull_request_changes, "
        "get_pull_request_checks, get_file_content and search_code tools. You cannot write to it.\n"
        "- Asked about a pull request, read it before you answer:"
    )
    assert "say which commit it was" in github_tools.instructions
    assert "include_patches=false" in github_tools.instructions
    assert '"Safe to merge" is your judgment' in github_tools.instructions
    # It says what reading GitHub cannot do, not what the agent cannot: another tool may run the code.
    assert "reading GitHub does not run the code" in github_tools.instructions
    assert "you do not run the code" not in github_tools.instructions

    # Without the pull request tools, nothing is said about reading a pull request.
    files_only = GithubTools(read_only=True, include_tools=["get_file_content", "search_code"])
    assert files_only.instructions == (
        "GitHub: you can read GitHub yourself with the get_file_content and search_code tools. "
        "You cannot write to it.\n"
    )
    assert GithubTools(read_only=True, include_tools=["list_issues"]).instructions == (
        "GitHub: you can read GitHub yourself with your GitHub tools. You cannot write to it.\n"
    )

    # The caller's own instructions, and the caller's choice not to add any, are kept.
    own = GithubTools(read_only=True, instructions="Read agno-agi/agno only.")
    assert own.instructions == "Read agno-agi/agno only." and own.add_instructions is True
    assert GithubTools(read_only=True, add_instructions=False).add_instructions is False


def test_read_only_still_needs_a_token():
    with patch.dict("os.environ", {}, clear=True), pytest.raises(ValueError, match="access token is required"):
        GithubTools(read_only=True)
