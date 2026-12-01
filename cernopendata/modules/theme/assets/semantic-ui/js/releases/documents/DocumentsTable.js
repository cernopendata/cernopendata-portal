import React, { useState, useEffect } from "react";
import { Table, Button, Icon, Pagination, Message } from "semantic-ui-react";
import AddItemsModal from "../shared/AddItemsModal";
import EditDocumentModal from "./EditDocumentModal";
import UploadImagesModal from "./UploadImagesModal";
import EditImageModal from "./EditImageModal";
import PreviewImageModal from "./PreviewImageModal";
import { fetchJson, usePagination } from "../shared/utils";
import RowActions from "../shared/RowActions";
import ConfirmDeleteModal from "../shared/ConfirmDeleteModal";

export default function DocumentsTable({
  experiment,
  releaseId,
  documents,
  setDocuments,
  editDisabled = false,
  viewDisabled = false,
  onContentChanged,
}) {
  const [editingDoc, setEditingDoc] = useState(null);

  const pageSize = 5;
  const { page, setPage, visible, totalPages } = usePagination(
    documents,
    pageSize,
  );

  const [addModalOpen, setAddModalOpen] = useState(false);

  const [images, setImages] = useState([]);
  const [imagesError, setImagesError] = useState(false);
  const [imageModalOpen, setImageModalOpen] = useState(false);
  const [previewImage, setPreviewImage] = useState(null);
  const [editingImage, setEditingImage] = useState(null);
  const [deletingDoc, setDeletingDoc] = useState(null);
  const [deletingImage, setDeletingImage] = useState(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`/releases/${experiment}/${releaseId}/images`)
      .then((response) => {
        if (!response.ok) throw new Error("Failed to load images");
        return response.json();
      })
      .then((data) => {
        if (!cancelled) setImages(data.images || []);
      })
      .catch((err) => {
        console.error(err);
        if (!cancelled) setImagesError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [experiment, releaseId]);

  async function deleteDocument(doc) {
    const data = await fetchJson(
      `/releases/${experiment}/${releaseId}/documents/${documents.indexOf(doc)}` +
        (doc.slug ? `?slug=${encodeURIComponent(doc.slug)}` : ""),
      { method: "DELETE" },
    );
    setDocuments(data.documents);
    if (doc.slug) {
      setImages((prev) => prev.filter((img) => img.parent_slug !== doc.slug));
    }
    onContentChanged();
  }

  async function deleteImage(image) {
    await fetchJson(
      `/releases/${experiment}/${releaseId}/images/${image.parent_slug}/${image.filename}`,
      { method: "DELETE" },
    );
    setImages((prev) =>
      prev.filter(
        (img) =>
          !(
            img.parent_slug === image.parent_slug &&
            img.filename === image.filename
          ),
      ),
    );
    onContentChanged();
  }

  return (
    <>
      <div>
        <div className="records-table-toolbar">
          <div className="records-table-toolbar-buttons">
            <Button
              color="blue"
              disabled={editDisabled}
              onClick={() => setAddModalOpen(true)}
            >
              <Icon name="plus" /> Add Document
            </Button>
            <Button
              color="blue"
              disabled={editDisabled || documents.length === 0}
              onClick={() => setImageModalOpen(true)}
            >
              <Icon name="image" /> Upload Images
            </Button>
          </div>
        </div>
        {imagesError && (
          <Message size="small" warning>
            <Icon name="warning sign" /> Could not load images. Some rows may be
            missing.
          </Message>
        )}
        <Table celled compact>
          <Table.Header>
            <Table.Row>
              <Table.HeaderCell collapsing>#</Table.HeaderCell>
              <Table.HeaderCell>Slug / Path</Table.HeaderCell>
              <Table.HeaderCell>Version</Table.HeaderCell>
              <Table.HeaderCell>Title</Table.HeaderCell>
              <Table.HeaderCell>Type</Table.HeaderCell>
              <Table.HeaderCell collapsing>Actions</Table.HeaderCell>
            </Table.Row>
          </Table.Header>
          <Table.Body>
            {visible.length === 0 ? (
              <Table.Row>
                <Table.Cell colSpan="6" textAlign="center">
                  No documents in this release.
                </Table.Cell>
              </Table.Row>
            ) : (
              visible.flatMap((doc, i) => {
                const docImages = images.filter(
                  (img) => img.parent_slug === doc.slug,
                );
                return [
                  <Table.Row key={`doc-${doc.slug || i}`}>
                    <Table.Cell collapsing>
                      {documents.indexOf(doc) + 1}
                    </Table.Cell>
                    <Table.Cell className="no-glossary">
                      {doc.slug || "—"}
                    </Table.Cell>
                    <Table.Cell className="no-glossary">
                      {doc.version || "—"}
                    </Table.Cell>
                    <Table.Cell>{doc.title || "—"}</Table.Cell>
                    <Table.Cell>{doc.type?.primary || "—"}</Table.Cell>
                    <Table.Cell collapsing>
                      <RowActions
                        onEdit={() => setEditingDoc(doc)}
                        onDelete={() => setDeletingDoc(doc)}
                        editDisabled={editDisabled}
                        viewDisabled={viewDisabled}
                        viewHref={
                          doc.slug
                            ? `/docs/${doc.slug}${doc.version != null ? `-v${doc.version}` : ""}`
                            : undefined
                        }
                      />
                    </Table.Cell>
                  </Table.Row>,
                  ...docImages.map((image) => (
                    <Table.Row
                      key={`img-${image.parent_slug}-${image.filename}`}
                    >
                      <Table.Cell collapsing />
                      <Table.Cell className="no-glossary">
                        <span className="image-row-url">{image.url}</span>
                        <Button
                          icon
                          basic
                          size="mini"
                          className="image-row-copy-btn"
                          title="Copy path"
                          onClick={() =>
                            navigator.clipboard.writeText(image.url)
                          }
                        >
                          <Icon name="copy outline" />
                        </Button>
                      </Table.Cell>
                      <Table.Cell />
                      <Table.Cell className="no-glossary">
                        {image.filename}
                      </Table.Cell>
                      <Table.Cell>Image</Table.Cell>
                      <Table.Cell collapsing>
                        <RowActions
                          onEdit={() => setEditingImage(image)}
                          onView={() => setPreviewImage(image)}
                          onDelete={() => setDeletingImage(image)}
                          editDisabled={editDisabled}
                        />
                      </Table.Cell>
                    </Table.Row>
                  )),
                ];
              })
            )}
          </Table.Body>
        </Table>

        {documents.length > pageSize && (
          <div className="records-table-pagination">
            <Pagination
              totalPages={totalPages}
              activePage={page + 1}
              onPageChange={(_, d) => setPage(d.activePage - 1)}
            />
          </div>
        )}
      </div>

      <AddItemsModal
        collection="documents"
        open={addModalOpen}
        onClose={() => setAddModalOpen(false)}
        experiment={experiment}
        releaseId={releaseId}
        existingItems={documents}
        onAdded={(newDocs) => {
          setDocuments((prev) => [...prev, ...newDocs]);
          onContentChanged();
        }}
      />

      <EditDocumentModal
        doc={editingDoc}
        onClose={() => setEditingDoc(null)}
        experiment={experiment}
        releaseId={releaseId}
        onSaved={(updated) => {
          setDocuments((prev) => {
            const idx = prev.indexOf(editingDoc);
            if (idx === -1) return prev;
            const next = [...prev];
            next[idx] = updated;
            return next;
          });
          onContentChanged();
        }}
      />

      <UploadImagesModal
        open={imageModalOpen}
        onClose={() => setImageModalOpen(false)}
        experiment={experiment}
        releaseId={releaseId}
        documents={documents}
        onUploaded={(newImages) => {
          setImages((prev) => [...prev, ...newImages]);
          onContentChanged();
        }}
      />

      <PreviewImageModal
        image={previewImage}
        onClose={() => setPreviewImage(null)}
      />

      <EditImageModal
        image={editingImage}
        onClose={() => setEditingImage(null)}
        experiment={experiment}
        releaseId={releaseId}
        onRenamed={(oldImage, newImage) => {
          setImages((prev) =>
            prev.map((img) =>
              img.parent_slug === oldImage.parent_slug &&
              img.filename === oldImage.filename
                ? newImage
                : img,
            ),
          );
          onContentChanged();
        }}
      />

      <ConfirmDeleteModal
        open={!!deletingDoc}
        itemLabel={
          deletingDoc?.slug ? `document ${deletingDoc.slug}` : "this document"
        }
        details="Uploaded images attached to this document will also be deleted."
        onConfirm={() => deleteDocument(deletingDoc)}
        onClose={() => setDeletingDoc(null)}
      />

      <ConfirmDeleteModal
        open={!!deletingImage}
        itemLabel={`image ${deletingImage?.filename}`}
        onConfirm={() => deleteImage(deletingImage)}
        onClose={() => setDeletingImage(null)}
      />
    </>
  );
}
